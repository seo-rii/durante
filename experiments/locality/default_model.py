#!/usr/bin/env python3
"""Estimate uninstrumented GCE AMD Milan CPU time from an ordinary v15 or v15r1 report."""
import argparse
from collections import Counter
from contextlib import nullcontext
import gzip
import json
from hashlib import sha256
from math import isfinite
from pathlib import Path
import re
from statistics import median
import sys

if __package__:
    from . import score_native as native, worker_clock
else:
    import score_native as native
    import worker_clock
sys.path.insert(0, str(native.HERE.parents[1]))
from collect import REP_BREAKDOWN_FIELDS, measurement_contract, parse_integer, require, uint

HERE = native.HERE
TICKS = 1_000_000_000
SOURCE = "44b3a129722676b2c69ee4418e6f2196c56f1a75"
# The GCC 14 worker and GCC 12 host build use the same source and prices.
# All calibration counts come from the original installation.
NEW_SOURCE = "5d64073ea5b93b946d93f528f6c0e0e454d5f05c"
NEW_CLIENT = "646c37af4b04f3a82091aa32be9c06f624bd7a615fa8d5330c7040d67672860f"
HOST_CLIENT = "fe77bd9687eab6dbf24e17661c38fbc44ee9fb5c034c5d885a3d4efc0077b91e"
# Pin the whole canonical model, including the development spread and
# measured engine. The report-only path never reads calibration labels.
BASIS_SHA256 = "3afa105b8d19c3fa10b66beb79b3f4e11e2dec261fc7cb694334020a04df1c13"
FROZEN_SHA256 = "a30d8beb9a8f1341ca3ba2a0b3a1e78fe8206c399dad13b79e717fdb246206bd"
PROFILE = "dynamorio-11.3-durante-v15-vm32m"
# Dispatch is installed only with the Linux replay backport. Bare clients
# used in direct counter experiments have no embedded worker identity.
R1_PROFILE = "dynamorio-11.3-durante-v15r1-vm32m"
R1_SOURCE = "cd71462ab02c2a8e50475dce5c98bd3a624fe526"
R1_CLIENT = "8287dcfe51e017fc442cf0bfcccdd0020500d9c40557726ece1102cd72f90ecf"
R1_HOST_CLIENT = "48fafa69c4334a556915abe74ff5402af8a50da3bb2cb776993c3d40a5bb1417"
R1_CORE = "ce086de134cab6a52a80bceb1271eee53f602f61d64b5671112a84a1790e56dc"
R1_REPLAY = "f4a67909125264d21545b0c47bd0bd02c393b54e2e0b46b104630ad65b25918b"
RUNTIME = {
    "runtime_source_commit": "6847bb210bea0ca11d1bf47704383d6a075da490",
    "runtime_patch_sha256": "bc899631e407d25e36bccdee29cf9a8451f479ea925a0f5d3d59781f9cf0e159",
    "runtime_code_replay_patch_sha256": "3f4ba63903ba7fa008ef6e31bbff7cb3f6033b153e7131e35f7ab73b254b44d7",
}
ENGINE = ("client", "drrun", "core", "v14")
CLOCK_UNIT = "instructions_plus_movs_stos_bytes_v1"
PROTECTION_FIELDS = {"meter_protection", "meter_protection_requested", "meter_protection_version", "vector"}
WORKER_RESULT = {"status", "verdict_source", "exit_code", "work_measurement_execution", "cpu_time_sampling"}
WORKER_ENVELOPES = {"work_measurement", "work_measurement_observation", "work_measurement_execution"}
WRAPPER_FIELDS = WORKER_RESULT | WORKER_ENVELOPES | {"execution", "measurement", "work_budget"}
OTHER_MODES = PROTECTION_FIELDS | {"latency_bound", "latency_bound_version", "memory_operand_bytes",
                                  "memory_operand_bytes_version", "cpuid_profile",
                                  "disallowed_cpu_features", "runtime_determinism"}
# Scales in ns for the ridge penalty. Every report uses the same prices.
SCALES = dict(launch=1.5e6, instructions=.08, movs_bytes=.04, stos_bytes=.07,
              serial_far=48000, parallel_far=9600, changes=2400, divides=3200,
              excess_x4=70, indirect=350, regions=1000, serial_pairs=4000,
              parallel_pairs=1800, serial_far_region_min=32000,
              region_fill_x1024=3000 / 1024, change_excess_min=2400,
              pressure_x128=500 / 128)
BASIS_FAR = ("serial_far", "parallel_far", "serial_far_region_min")
SPANS = (256, 4096)  # Counts of 4 KiB regions, corresponding to 1 and 16 MiB.
AREA = {f"{lane}_far_regions_{span}": (lane + "_far", span)
        for span in SPANS for lane in ("serial", "parallel")}
KEYS = (*(k for k in SCALES if k not in BASIS_FAR), *AREA)
WORK = ("launch", *native.BASE)
CALIBRATION_WALKS = ("walk1_linear", "walk4_linear", "walk1_permuted", "walk4_permuted")
AREA_WALKS = ("load_l1_serial", "load_l1_parallel", "load_large_serial", "load_large_parallel")
FLOORS = {key: .25 if key in native.BASE else 0. for key in SCALES}
IDENTIFIERS = ("case", "problem", "source_sha256", "binary_sha256", "input_sha256", "request_sha256")


def unique(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "duplicate JSON key")
    return data


def decode_report(raw):
    # The raw collectors distinguish integer zero from the JSON token -0.
    # Use their integer decoder here as well, before checking field types.
    def finite(token):
        value = float(token)
        require(isfinite(value), "nonfinite JSON")
        return value

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_int=parse_integer,
                      parse_float=finite, parse_constant=finite)
    if b"\\u" in raw:
        # Python accepts escaped lone surrogates. A UTF-8 round trip
        # rejects those while retaining correctly paired escapes.
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    return data


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def capture(path, group, *, randomized=False):
    meta, rows = native.load(path, group, randomized=randomized)
    require(meta.get("clock") is True and meta.get("client_options") == ["-rep_bytes"]
            and all(k in meta for k in ENGINE) and all("activity" in r for r in rows),
            "expected paired ordinary v15 measurements with a live clock")
    return {k: meta[k] for k in ENGINE}, rows


def distinct(left, right):
    for key in IDENTIFIERS:
        require({r[key] for r in left}.isdisjoint(r[key] for r in right), "panels share " + key)


def training():
    engine, rows = capture(HERE / "native216.jsonl", "native")
    for name, n in (("fresh", 128), ("atlas", 512), ("refine", 128)):
        other, more = capture(HERE / f"{name}{n}.jsonl", name)
        require(engine == other, "inconsistent training clients")
        distinct(rows, more)
        rows.extend(more)
    return engine, rows


def terms(work):
    serial = work["serial_near"] + work["serial_far"]
    parallel = work["parallel_near"] + work["parallel_far"]
    # On a completed, uninterrupted run a due entry starts at most
    # one chain pair and always charges at least one instruction.
    require(serial + parallel <= work["blocks"] <= work["instructions"],
            "inconsistent samples and instruction count")
    # Separate the initial population of the 1,024 sets from sustained
    # turnover. This monotone term reaches half its asymptote at 1,024
    # insertions. Keep 10 bits of fractional precision for small inputs.
    regions = work["regions"]
    fill = (regions << 20) // (regions + 1024)
    # Each minimum bounds an interaction between aggregate counts. The
    # events need not come from the same block or even the same thread.
    # Scale the cost per distant hop by the observed working set. The
    # fixed caps prevent indefinite growth with the number of insertions.
    # Keep the products integral even for one hop in one region.
    # A confirmed bounded hop already has its own sampled delay, or
    # stays local. It still counts toward the base cost of a pair.
    # Keep the raw locality counters intact for segment reconciliation.
    far_hops = {"serial_far": work["serial_far"] - work.get("bounded_hops", 0),
                "parallel_far": work["parallel_far"]}
    require(far_hops["serial_far"] >= 0, "bounded hops exceed distant serial pairs")
    area = {key: far_hops[far] * min(regions, span) for key, (far, span) in AREA.items()}
    # The report preserves both raw observations. Price only changes
    # outside a repeating pattern and divides without confirmed overlap.
    changes = work["changes"] - work.get("periodic_changes", 0)
    divides = work["divides"] - work.get("overlapped_divides", 0)
    return {**work, **area, "changes": changes, "divides": divides,
            "serial_pairs": serial, "parallel_pairs": parallel,
            "serial_far_region_min": min(far_hops["serial_far"], regions),
            "region_fill_x1024": fill,
            "change_excess_min": min(changes, work["excess_x4"])}


def features(row):
    return terms(native.all_features(row))


def area_walks():
    """Four fixed-size traversals from the first dependency experiment only."""
    from experiments.locality import dependency_controls as dc

    registered = dc.registrations()
    run = dc.read(dc.ARCHIVE)
    dc.validate(run, registered)
    walks = []
    for name in AREA_WALKS:
        spec = registered[name]
        rows = [r for r in run["rows"] if r["case"] == "dependency_" + name and r["arm"] == "v15"]
        require(len(rows) == 3 and all(features(r) == features(rows[0]) for r in rows),
                "inconsistent calibration traversals")
        walks.append(dict(rows[0], problem=name, input_sha256=spec["input_sha256"],
                          gce_samples_ns=spec["gce_samples_ns"]))
    return walks


def price_area(prices, walks):
    """Replace the original far-hop terms, keeping every other coefficient."""
    import numpy as np

    fixed = {k: v for k, v in prices.items() if k not in BASIS_FAR}
    observed = [features(r) for r in walks]
    reference = np.array([median(r["gce_samples_ns"]) for r in walks])
    rest = np.array([estimate_ns(x, {"prices": fixed}) for x in observed])
    design = np.array([[x[k] for k in AREA] for x in observed]) / reference[:, None]
    rates = native.nnls(design, (reference - rest) / reference)
    return {**fixed, **{k: round(float(format(rate, ".10g")) * TICKS) for k, rate in zip(AREA, rates)}}


def rep_prices(prices):
    """A stream-count prior. The original fit had no large REP operations."""
    write = prices["stos_bytes"]
    # Beyond 1 MiB charge at least one read and one write for a copy.
    # Beyond 16 MiB allow one further transfer per operand. These prices
    # reuse the STOS rate and are not learned from any held-out timings.
    return dict(movs_wide_bytes=max(0, 2 * write - prices["movs_bytes"]),
                movs_stream_bytes=2 * write, stos_wide_bytes=0, stos_stream_bytes=write)


def fit(rows, keys=KEYS, *, anchors=(), cross_fit=False, balance=True, comparison_rows=None):
    """Fit the original rows. Optional replacement counts only enter prediction."""
    import numpy as np

    # Reproduce the original problem-balanced fit and ridge selection.
    # Each fold gets its own far-hop prices from the same traversal suite.
    # No solver held out in that fold contributes to either step.
    area = [*anchors, *area_walks()] if set(AREA) <= set(keys) else None
    if area:
        keys = tuple(k for k in SCALES if k in keys or k in BASIS_FAR)
    extract = native.features if keys == WORK else features
    inputs = [*rows, *anchors]
    work = list(map(extract, inputs))
    held_out = work
    if comparison_rows is not None:
        require(cross_fit and len(rows) == len(comparison_rows) and all(
            all(old[k] == new[k] for k in native.IDENTITY)
            for old, new in zip(rows, comparison_rows)), "different cross-fit registrations")
        held_out = list(map(extract, comparison_rows))
    x = np.array([[priced_units(d, k) for k in keys] for d in work], dtype=float)
    y = np.array([median(r["gce_samples_ns"]) for r in inputs])
    group = np.array([r["problem"] for r in rows] + [None] * len(anchors), dtype=object)
    scale = np.array([SCALES[k] for k in keys])
    design = x * scale / y[:, None]
    # Preserve a positive charge on instructions and both exact byte counts.
    floor = np.array([FLOORS[k] for k in keys])

    def weights(train, ridge):
        selected = design[train]
        n = len(keys)
        system = np.column_stack((selected, 1 - selected @ floor))
        if balance:
            # Each problem gets equal total weight regardless of its number
            # of registered cases. Keep the individual walk weights at 1.
            names = group[train]
            counts = Counter(name for name in names if name is not None)
            average = sum(counts.values()) / len(counts)
            factors = [average / counts[g] if g is not None else 1. for g in names]
            system *= np.sqrt(factors)[:, None]
        # Reduce the augmented problem once per fit. NNLS then solves
        # small triangular systems while choosing the active columns.
        penalty = np.eye(n, n + 1) * ridge**.5
        reduced = np.linalg.qr(np.vstack((system, penalty)), mode="r")
        return floor + native.nnls(reduced[:n, :n], reduced[:n, n])

    folds = [group == g for g in sorted({r["problem"] for r in rows})]
    require(len(folds) > 1, "too few training problems")

    def loss(ridge):
        return float(np.mean([np.mean(np.abs(np.log(design[test] @ weights(~test, ridge))))
                              for test in folds]))

    ridge = min((.03, .3, 3., 30.), key=loss)

    def prices(train):
        rates = scale * weights(train, ridge)
        # Limit significance for reproducible rounding across BLAS builds.
        base = {k: round(float(format(rate, ".10g")) * TICKS) for k, rate in zip(keys, rates)}
        return price_area(base, area) if area else base

    fitted = {"ridge": ridge, "ticks_per_ns": TICKS, "prices": prices(slice(None))}
    if area:
        fitted["rep_prices"] = rep_prices(fitted["prices"])
    if not cross_fit:
        return fitted
    # These scores characterize development. The penalty was selected
    # on the same folds. The independent study uses the frozen file.
    predictions = [None] * len(rows)
    for test in folds:
        candidate = {"prices": prices(~test)}
        if area:
            candidate["rep_prices"] = rep_prices(candidate["prices"])
        for i in np.flatnonzero(test):
            predictions[i] = estimate_ns(held_out[i], candidate)
    return fitted, predictions


def development_factor(rows, estimates):
    """95th percentile of two-sided error factors, rounded out to 0.001."""
    factors = []
    for row, estimate in zip(rows, estimates, strict=True):
        a, b = sorted((native.twice_median(row["gce_samples_ns"]), 2 * estimate))
        require(a > 0, "an error factor requires positive times")
        factors.append((1000 * b + a - 1) // a)
    return sorted(factors)[(95 * len(factors) - 1) // 100]


def development_band(ns, model):
    # This describes the spread of errors in the development data. There
    # is no coverage guarantee on a new solver, CPU, or workload mix.
    factor = model["training"]["p95_error_factor_x1000"]
    return ns * 1000 // factor, (ns * factor + 999) // 1000


def calibrate(engine, rows):
    # Bind learned prices to the measured counters and references. Do not
    # include local CPU times, wall times or the v14 baseline in training.
    anchors = calibration_walks(engine)
    walks = [*anchors, *area_walks()]
    for key in ("problem", "binary_sha256", "input_sha256"):
        require({r[key] for r in rows}.isdisjoint(r[key] for r in walks),
                "calibration walks overlap native " + key)
    data = [[r["problem"], r["binary_sha256"], r["input_sha256"], r["gce_samples_ns"], features(r)]
            for r in [*rows, *walks]]
    maxima = {k: max(priced_units(r[-1], k) for r in data) for k in KEYS}
    anchor_only = [k for k in KEYS if all(priced_units(r[-1], k) == 0 for r in data[:len(rows)])]
    prices, estimates = fit(rows, anchors=anchors, cross_fit=True)
    return dict(schema=2, authority="diagnostic_only", source_commit=SOURCE, engine=engine,
                training=dict(rows=len(rows), problems=len({r["problem"] for r in rows}), walks=len(walks),
                              basis_sha256=BASIS_SHA256,
                              counters_and_reference_sha256=fingerprint(data),
                              p95_error_factor_x1000=development_factor(rows, estimates),
                              maxima=maxima, walk_only=anchor_only), **prices)


def read_model():
    model = json.loads((HERE / "model.json").read_bytes(), object_pairs_hook=unique)
    require(fingerprint(model) == FROZEN_SHA256, "changed frozen model")
    require(model["schema"] == 2 and model["authority"] == "diagnostic_only"
            and model["training"]["basis_sha256"] == BASIS_SHA256
            and model["source_commit"] == SOURCE and model["ticks_per_ns"] == TICKS
            and set(model["engine"]) == set(ENGINE) and set(model["prices"]) == set(KEYS)
            and model["rep_prices"] == rep_prices(model["prices"])
            and all(type(v) is int and v >= 0 for v in model["prices"].values())
            and all(model["prices"][k] > 0 for k in native.BASE)
            and uint(model["training"]["p95_error_factor_x1000"], "factor") >= 1000
            and set(model["training"]["maxima"]) == set(KEYS)
            and all(type(v) is int and v > 0 for v in model["training"]["maxima"].values())
            and set(model["training"]["walk_only"]) <= set(KEYS), "invalid model")
    return model


def priced_units(data, key):
    """Apply v2 additions after measuring the raw footprint and its interactions."""
    if key == "regions":
        return data[key] + data.get("write_evictions", 0)
    if key == "pressure_x128":
        # The same price applies to both counters. Load delay uses
        # four units per instruction and pressure uses 128.
        return data[key] + 32 * data.get("load_delay_x4", 0)
    return data[key]


def estimate_ns(data, model):
    ticks = sum(priced_units(data, k) * price for k, price in model["prices"].items())
    if "movs_wide_bytes" in data:
        ticks += sum(data[k] * price for k, price in model.get("rep_prices", {}).items())
    return (ticks + TICKS - 1) // TICKS


def check_keys(data, *, optional=(), forbidden=()):
    """Do not let a case-insensitive receiver see a different measurement."""
    for key in data:
        folded = key.casefold()
        require(folded not in forbidden, "unsupported measurement option")
        require(key == folded or (folded not in data and folded not in optional), "noncanonical report field")


def exact_object(data, expected):
    """Match a fixed receipt of JSON objects and scalars, including number types."""
    if not isinstance(data, dict) or data.keys() != expected.keys():
        return False
    for key, value in expected.items():
        actual = data[key]
        if isinstance(value, dict):
            if not exact_object(actual, value):
                return False
        elif type(actual) is not type(value) or actual != value:
            return False
    return True


def diagnostic(report):
    require(uint(report.get("schema"), "schema") == 1 and report.get("authority") == "diagnostic_only"
            and report.get("integrity_verified") is False
            and report.get("target_libc_attested", False) is False
            and exact_object(report.get("measurement_contract"), measurement_contract()),
            "incompatible diagnostic contract")


def exact_progress(report):
    rep = report.get("rep_breakdown")
    require(isinstance(rep, dict), "missing terminal REP partition")
    return {"instructions": uint(report.get("instructions"), "instructions"),
            **{k: uint(rep.get(k), k) for k in ("movs_bytes", "stos_bytes")}}


def worker_language(data, report):
    # Most RunResponse objects only identify the family. Registered
    # captures may also record the request language. It is never priced.
    # The worker resolves a request after trimming space and uppercasing.
    labels = (obj[k] for obj in (data, report) for k in ("lang", "language") if k in obj)
    languages = []
    for label in labels:
        require(isinstance(label, str) and label.strip().isascii(), "invalid worker language")
        languages.append(label.strip().upper())
    if languages:
        lang = languages[0]
        family = report.get("family")
        require(all(other == lang for other in languages) and (
            (family == "cpp" and lang in ("C17", "CPP20")) or
            (family == "native" and lang in ("RUST2024", "FORTRAN2018", "PASCAL"))),
            "unsupported or inconsistent worker language")
        return lang
    return None


def cli_counts(row):
    """Compare additive measurements before pricing a launch or discounting changes."""
    work = reported_work(row)
    locality = row["locality"]
    require(locality["serial_pairs"] + locality["parallel_pairs"] <= work["blocks"] <= work["instructions"],
            "inconsistent samples and instruction count")
    del work["launch"]
    # The old client reported entry counts even without REP locality.
    work.update({key: row["rep_breakdown"][key] for key in native.REP_ENTRIES})
    for key in ("signals_observed", "unsupported_rep_entries"):
        require(uint(row.get(key), key) == 0, "ineligible Durante image")
    return work


def cli_root(outcome, report):
    # A full run names the supervised root. A child may have exited
    # nonzero without changing the root's successful exit.
    check_keys(report, optional=("root_pid", "processes", "segments"))
    if not ({"processes", "segments"} & report.keys()) and (
            outcome is None or "root_pid" not in outcome and "root_pid" not in report):
        return
    root = uint(report.get("root_pid"), "root_pid")
    rows = report.get("processes")
    require(isinstance(rows, list) and len(rows) == uint(report.get("process_count"), "process_count"),
            "inconsistent Durante process tree")
    processes = {}
    for row in rows:
        require(isinstance(row, dict), "invalid Durante process")
        check_keys(row, optional=("exit_code", "rep_locality"), forbidden=OTHER_MODES)
        pid = uint(row.get("pid"), "pid", 2**31 - 1)
        require(pid and pid not in processes, "invalid or duplicate process ID")
        uint(row.get("exit_code"), "exit_code", 255)
        processes[pid] = row
    require(root in processes, "missing Durante root")
    require(processes[root]["exit_code"] == 0, "unsuccessful Durante root")
    if outcome is not None:
        require(uint(outcome.get("root_pid"), "root_pid") == root
                and processes[root]["exit_code"] == outcome["exit_code"], "root exit status disagrees with records")

    # A compact exit-only projection has no image counters to reconcile.
    if "segments" not in report and all(row.keys() <= {"pid", "exit_code"} for row in rows):
        return
    segments = report.get("segments")
    require(isinstance(segments, list) and len(segments) == uint(report.get("image_count"), "image_count"),
            "inconsistent Durante image count")
    expected = cli_counts(report)
    seen, exited = set(), set()
    images, totals = Counter(), Counter()
    by_process = {pid: Counter() for pid in processes}
    for image in segments:
        require(isinstance(image, dict), "invalid Durante image")
        check_keys(image, optional=("exit_code", "rep_locality"), forbidden=OTHER_MODES)
        pid = uint(image.get("pid"), "pid")
        name = image.get("segment")
        require(pid in processes and pid not in exited and isinstance(name, str)
                and re.fullmatch(f"{pid}-[0-9]+", name) and name not in seen
                and uint(image.get("threads"), "threads") > 0, "invalid Durante image identity")
        seen.add(name)
        images[pid] += 1
        if image.get("exit_code") is not None:
            require(uint(image["exit_code"], "exit_code", 255) == processes[pid]["exit_code"],
                    "Durante image and process exits disagree")
            exited.add(pid)
        counts = cli_counts(image)
        require(counts.keys() == expected.keys(), "mixed Durante image capabilities")
        by_process[pid].update(counts)
    for pid, row in processes.items():
        require(pid in exited and uint(row.get("images"), "images") == images[pid]
                and cli_counts(row) == dict(by_process[pid]), "inconsistent Durante process totals")
        totals.update(by_process[pid])
    # Python sums cannot wrap. Every asserted count was checked as uint64.
    require(dict(totals) == expected, "inconsistent Durante tree totals")


def worker_cpu_time(data):
    # A partial result can omit either clock. If supplied, both units must
    # describe one selected run, including after CPU normalization. Peers
    # round separately and cannot be treated as a single batch execution.
    check_keys(data, optional=("cpu_time_ns", "cpu_time_ms", "steps", "match", "started_participants",
                               "communication_cpu_by_role"))
    require(data.get("steps") in (None, []) and data.get("match") is None
            and data.get("communication_cpu_by_role") in (None, [])
            and uint(data.get("started_participants", 0), "started_participants") == 0,
            "expected a single batch result")
    ms = uint(data["cpu_time_ms"], "cpu_time_ms") if "cpu_time_ms" in data else None
    if "cpu_time_ns" not in data:
        return ms
    rounded = (uint(data["cpu_time_ns"], "cpu_time_ns") + 999_999) // 1_000_000
    require(ms is None or ms == rounded, "inconsistent worker CPU time")
    return rounded


def raw_resources(data, outcome):
    # Compare the actual instrumented execution only with its own raw
    # resource limits. Neither telemetry nor nominal limits affect prices.
    check_keys(data, optional=("wall_time_ms", "memory_kb", "raw_cpu_time_ms",
                               "time_ms", "process_cpu_time_ms",
                               "raw_cpu_time_ns", "score", "cpu_time_normalization"))
    require(data.get("score") is None and data.get("cpu_time_normalization") is None,
            "unexpected credit for a diagnostic run")
    for key in ("time_ms", "process_cpu_time_ms", "memory_kb", "wall_time_ms"):
        if key in data:
            uint(data[key], key)
    for key in ("cpu_time_ns", "cpu_time_ms"):
        raw = "raw_" + key
        if raw in data:
            require(uint(data[raw], raw) == data.get(key, 0), "inconsistent raw " + key)
    if "raw_limits" not in outcome:
        require("nominal_limits" not in outcome, "missing raw limits")
        return
    limits = outcome["raw_limits"]
    require(isinstance(limits, dict) and set(limits) == {"cpu_time_ms", "wall_time_ms", "memory_mb"},
            "invalid raw resource limits")
    cpu = uint(limits["cpu_time_ms"], "cpu_time_ms")
    wall = uint(limits["wall_time_ms"], "wall_time_ms")
    memory = uint(limits["memory_mb"], "memory_mb")
    require(0 < cpu <= wall <= 600_000 and 0 < memory <= 4096, "invalid raw resource limits")
    if "nominal_limits" in outcome:
        nominal = outcome["nominal_limits"]
        require(isinstance(nominal, dict)
                and nominal.keys() <= {"time_ms", "memory_mb", "wall_time_ms", "output_bytes", "workspace_bytes"}
                and 0 < uint(nominal.get("time_ms"), "nominal time") <= cpu
                and 0 < uint(nominal.get("memory_mb"), "nominal memory") <= memory
                and uint(nominal.get("wall_time_ms", 0), "nominal wall time") <= wall
                and uint(nominal.get("output_bytes", 0), "output bytes") <= 64 << 20
                and uint(nominal.get("workspace_bytes", 0), "workspace bytes") <= 1 << 30,
                "invalid nominal limits or smaller raw envelope")
    for key, maximum in (("cpu_time_ns", cpu * 1_000_000), ("cpu_time_ms", cpu),
                         ("wall_time_ms", wall), ("memory_kb", memory * 1024)):
        if key in data:
            require(uint(data[key], key) <= maximum, "completed run exceeds raw " + key)


def timeout_evidence(data, ms):
    """Check the native CPU stop independently of the simulated deadline."""
    require(ms is None or ms > 1, "native timeout did not exceed the minimum request limit")
    fields = {"cpu_time_normalization", "raw_cpu_time_ms", "raw_cpu_time_ns", "cpu_time_sampling"}
    check_keys(data, optional=fields)
    if fields.isdisjoint(data):
        return  # Compact uncalibrated responses can omit one or both clocks.

    # Match Aonohako's observationCPUOverrun. Only a calibrated native
    # primary can include raw counters or a failed short-case repeat.
    norm = data.get("cpu_time_normalization")
    require(isinstance(norm, dict) and norm.keys() == {
        "method", "reference_time_ns", "observed_time_ns", "scale_ppm"
    } and norm["method"] == "go-fixed-int-v1", "missing native CPU calibration")
    ref = uint(norm["reference_time_ns"], "reference time")
    observed = uint(norm["observed_time_ns"], "observed time")
    require(ref and observed and uint(norm["scale_ppm"], "CPU scale") ==
            min((1 << 63) - 1, (ref * 1_000_000 + observed - 1) // observed),
            "invalid native CPU calibration")

    def clocks(row):
        require(isinstance(row, dict), "invalid native CPU sample")
        check_keys(row, optional=("status", "cpu_time_ns", "cpu_time_ms", "raw_cpu_time_ns", "raw_cpu_time_ms"))
        ns = uint(row.get("cpu_time_ns"), "normalized CPU ns")
        raw = uint(row.get("raw_cpu_time_ns"), "raw CPU ns")
        require(ns < (1 << 64) - 1 and ns == (raw * ref + observed - 1) // observed
                and uint(row.get("cpu_time_ms"), "normalized CPU ms") == (ns + 999_999) // 1_000_000
                and uint(row.get("raw_cpu_time_ms"), "raw CPU ms") == (raw + 999_999) // 1_000_000,
                "inconsistent calibrated CPU sample")
        return ns, raw

    primary = clocks(data)
    if "cpu_time_sampling" not in data:
        return
    repeat = data["cpu_time_sampling"]
    require(isinstance(repeat, dict) and repeat.keys() == {"method", "selected_sample", "samples"}
            and repeat["method"] == "short-case-median-v1"
            and uint(repeat["selected_sample"], "selected sample") == 0,
            "native timeout cannot select a median")
    rows = repeat["samples"]
    require(isinstance(rows, list) and len(rows) in (2, 3), "invalid CPU repeat count")
    # The native request limit is not supplied here. Some legal whole-ms
    # limit must fit every accepted sample and exclude the final timeout.
    for index, row in enumerate(rows[:-1]):
        ns, _ = clocks(row)
        require(row.get("status") == "Accepted" and row["cpu_time_ms"] <= 600_000
                and row["cpu_time_ms"] < ms and (index != 0 or ns <= 100_000_000),
                "impossible accepted CPU repeat")
    require(clocks(rows[-1]) == primary and rows[-1].get("status") == "Time Limit Exceeded",
            "native timeout differs from final CPU sample")


def batch_observation(data):
    # The outer status describes native grading. Only the subsequent
    # contestant replay supplies work. A CPU stop can have no exit code.
    require(not ({"execution", "work_budget", "work_measurement_execution"} & data.keys()),
            "ambiguous batch observation")
    block = data["work_measurement_observation"]
    require(isinstance(block, dict)
            and block.keys() <= {"version", "authority", "state", "reason", "output_check", "stdin_sha256", "report"}
            and uint(block.get("version"), "observation version") == 1
            and block.get("authority") == "diagnostic_only" and block.get("state") == "complete"
            and block.get("reason", "") == "", "expected a complete v1 batch observation")
    if "stdin_sha256" in block:
        digest = block["stdin_sha256"]
        require(isinstance(digest, str) and len(digest) == 64
                and all(c in "0123456789abcdef" for c in digest), "invalid shared stdin digest")
    ms = worker_cpu_time(data)
    source = data.get("verdict_source")
    if data.get("status") == "Time Limit Exceeded":
        timeout_evidence(data, ms)
        require(source in ("cpu_time", "cpu_time_cgroup", "cpu_time_final", "cpu_time_cgroup_final")
                and block.get("output_check") == "expected_output", "missing CPU timeout replay evidence")
    else:
        require(data.get("status") in ("Accepted", "Wrong Answer") and source in ("stdout", "file_output", "spj")
                and uint(data.get("exit_code"), "exit_code") == 0 and block.get("output_check") == "native_output",
                "missing native output comparison")
    report = block.get("report")
    require(isinstance(report, dict) and "engine_profile" in report, "missing Aonohako observation report")
    worker_language(data, report)
    return report


def unwrap(data):
    """Accept a Durante run, an Aonohako result, or the work object directly."""
    require(isinstance(data, dict), "expected a JSON report")
    check_keys(data, optional=WRAPPER_FIELDS | {"instructions", "target_libc_attested", "lang", "language", "limit_ms"},
               forbidden=OTHER_MODES)
    require(all(not key.casefold().startswith("work_measurement") or key in WORKER_ENVELOPES for key in data),
            "unsupported worker result")
    wrappers = data.keys() & {"measurement", "work_measurement", "work_measurement_observation"}
    if not wrappers:
        require(not ({"execution", "work_measurement_execution", "work_budget"} & data.keys()), "missing work")
        if "engine_profile" not in data:
            cli_root(None, data)
        return data
    require(len(wrappers) == 1 and "instructions" not in data, "ambiguous report")
    if "work_measurement_observation" in wrappers:
        return batch_observation(data)
    if "measurement" in wrappers:
        diagnostic(data)
        require(not WORKER_RESULT.intersection(data), "expected an ordinary Durante run")
        outcome = data.get("execution")
        require(isinstance(outcome, dict) and outcome.get("state") == "complete"
                and outcome.get("cleanup_complete") is True
                and outcome.get("records_cleanup_complete", True) is True
                and outcome.get("signal") is None and outcome.get("cancel_signal") is None
                and uint(outcome.get("exit_code"), "exit_code") == 0, "unsuccessful Durante run")
        check_keys(outcome, optional=("signal", "cancel_signal", "records_cleanup_complete", "root_pid"))
        report = data["measurement"]
        require(isinstance(report, dict) and report.get("valid") is True, "invalid Durante measurement")
        cli_root(outcome, report)
        if "work_budget" in data:
            receipt = data["work_budget"]
            require(isinstance(receipt, dict), "missing Durante budget")
            limit = uint(receipt.get("limit"), "limit")
            counts = exact_progress(report)
            expected = dict(version=1, unit=CLOCK_UNIT, limit=limit, status="within_budget",
                            observation="terminal", overflow_mask=0, **counts)
            require(sum(counts.values()) <= limit and exact_object(receipt, expected),
                    "work budget disagrees with terminal counters")
    else:
        # Only a native primary can carry a short-case median. An explicit
        # measurement executes one guest and cannot also select a repeat.
        require(not ({"execution", "work_budget", "cpu_time_sampling"} & data.keys()), "ambiguous Aonohako result")
        require(uint(data.get("exit_code"), "exit_code") == 0, "unsuccessful Aonohako run")
        report = data["work_measurement"]
        require(isinstance(report, dict) and "engine_profile" in report, "invalid work_measurement")
        worker_language(data, report)
        worker_cpu_time(data)
        if "work_measurement_execution" in data:
            outcome = data["work_measurement_execution"]
            require(isinstance(outcome, dict) and outcome.get("authority") == "diagnostic_only"
                    and outcome.get("state") == "complete", "interrupted Aonohako run")
            check_keys(outcome, optional=("clock", "termination_source", "output_matches", "raw_limits", "nominal_limits"))
            raw_resources(data, outcome)
            # A completed diagnostic with a raw resource envelope has no
            # competitive verdict. The output comparison can be false.
            require(("status" not in data or data["status"] == "Container Initialization Failed")
                    and ("verdict_source" not in data or data["verdict_source"] == "durante_complete"),
                    "conflicting Aonohako diagnostic outcome")
            if "status" in data or "termination_source" in outcome or "output_matches" in outcome:
                require(outcome.get("termination_source") in ("stdout", "file_output")
                        and type(outcome.get("output_matches")) is bool,
                        "incomplete Aonohako output comparison")
            if "clock" in outcome:
                clock = outcome["clock"]
                require(isinstance(clock, dict), "missing Aonohako clock")
                budget = uint(clock.get("budget"), "budget")
                progress = exact_progress(report)
                expected = dict(version=1, metric=CLOCK_UNIT, budget=budget, state="observed", progress=progress)
                require(sum(progress.values()) <= budget and exact_object(clock, expected),
                        "raw work clock disagrees with terminal counters")
        else:
            require(("status" not in data or data["status"] in ("Accepted", "Wrong Answer"))
                    and ("verdict_source" not in data or
                         data["verdict_source"] in ("stdout", "file_output", "spj", "entry_state")),
                    "conflicting Aonohako outcome")
    return report


def report_features(report, engine):
    """Validate the public summary. A well-formed observation is still untrusted."""
    require(isinstance(report, dict), "expected a JSON report")
    check_keys(report, optional=("target_libc_attested", "reason", "valid", "engine_profile", "dispatch_profile",
                                 "installation", "lang", "language", "rep_locality"),
               forbidden=OTHER_MODES | WRAPPER_FIELDS)
    require(not any(key.casefold().startswith("work_measurement") for key in report), "nested worker result")
    diagnostic(report)
    require(report.get("metric") == "bb_entry_app_instructions" and report.get("scope") == "process_tree_user_code",
            "incompatible scope or metric")
    require(report.get("complete") is True and report.get("quality") == "uninterrupted"
            and uint(report.get("signals_observed"), "signals_observed") == 0
            and report.get("rep_bytes_enabled") is True and report.get("rep_telemetry_status") == "movs_stos_only"
            and uint(report.get("unsupported_rep_entries"), "unsupported_rep_entries") == 0
            and report.get("reason", "") == "",
            "expected uninterrupted ordinary native work with complete REP coverage")
    require(report.get("valid", True) is True, "invalid collector report")
    if "engine_profile" in report:
        require(report["engine_profile"] in (PROFILE, R1_PROFILE) and report.get("dispatch_profile") == "default"
                and uint(report.get("client_version"), "client_version") == 1
                and "installation" in report and report.get("family") in ("cpp", "native"),
                "incompatible Aonohako profile")
        worker_language(report, report)
        processes, images = "processes", "images"
    else:
        require(report.get("valid") is True and "dispatch_profile" not in report
                and "installation" not in report, "missing collector identity")
        processes, images = "process_count", "image_count"
    require(0 < uint(report.get(processes), processes) <= uint(report.get(images), images),
            "invalid process tree")
    if "installation" in report:
        installation = report["installation"]
        common = dict(RUNTIME, unchanged_before_after=True, launcher_sha256=engine["drrun"],
                      release_core_sha256=engine["core"])
        if report["engine_profile"] == R1_PROFILE:
            common.update(release_core_sha256=R1_CORE, runtime_code_replay_patch_sha256=R1_REPLAY)
            builds = ((R1_SOURCE, R1_CLIENT), (R1_SOURCE, R1_HOST_CLIENT))
        else:
            builds = ((SOURCE, engine["client"]), (NEW_SOURCE, NEW_CLIENT), (NEW_SOURCE, HOST_CLIENT))
        require(any(exact_object(installation, dict(common, source_commit=source, client_sha256=client))
                    for source, client in builds),
                "incompatible installation")
        modern = installation["source_commit"] in (NEW_SOURCE, R1_SOURCE)
        require(("rep_locality" in report) == modern,
                "REP locality disagrees with installation")
    work = reported_work(report)
    if "installation" in report:
        require(("periodic_changes" in work) == modern,
                "activity version disagrees with installation")
    return terms(work)


def reported_work(report):
    """Validate one image, process or tree using the same ordinary counter schema."""
    rep = report.get("rep_breakdown")
    require(isinstance(rep, dict) and set(rep) == {"version", *REP_BREAKDOWN_FIELDS}
            and uint(rep["version"], "REP version") == 1, "missing REP breakdown")
    for unit in ("bytes", "entries"):
        fields = ["movs_" + unit, "stos_" + unit]
        require(sum(uint(rep[k], k) for k in fields) == uint(report.get("rep_" + unit), "rep_" + unit),
                "invalid REP partition")
    for kind in ("movs", "stos"):
        require(not rep[kind + "_bytes"] or rep[kind + "_entries"], "bytes without REP entries")
    work = native.work(report.get("instructions"), rep["movs_bytes"], rep["stos_bytes"],
                       report.get("locality"))
    require(report["rep_entries"] <= work["instructions"], "more REP entries than instructions")
    if "rep_locality" in report:
        work.update(native.rep_locality(report["rep_locality"], rep))
    work.update(native.activity(report.get("activity"), serial_far=work["serial_far"]))
    return work


def predict(report, model, *, limit_ms=None):
    return _predict(report, model, fingerprint(model), limit_ms)


def _predict(report, model, model_digest, limit_ms):
    report = unwrap(report)
    data = report_features(report, model["engine"])
    ns = estimate_ns(data, model)
    low, high = development_band(ns, model)
    if limit_ms is not None:
        require(uint(limit_ms, "time limit") > 0, "time limit must be positive")
    # Keep the JSONL field order identical to Aonohako's V15Estimate.
    # Only the registered prices support the worker clock.
    projection = {}
    if model_digest == FROZEN_SHA256:
        projection["worker_projection"] = worker_clock.estimate(worker_clock.WORKER(ns, data, model), limit_ms)
    result = {"authority": "diagnostic_only", "trusted_verdict_eligible": False,
              "reference_cpu_platform": "GCE AMD Milan", "model_sha256": model_digest, "estimated_cpu_ns": ns,
              "estimated_cpu_ms_ceil": (ns + 999_999) // 1_000_000,
              **projection,
              "development_p95_band_ns": {"low": low, "high": high},
              "installation_matched": "installation" in report,
              "rep_locality_available": "rep_locality" in report,
              # The ordinary instruction still counts. Calibration has no
              # controlled price for repeating the setup at small sizes.
              "rep_entries_without_setup_price": {k: report["rep_breakdown"][k] for k in native.REP_ENTRIES},
              "priced_from_rep_prior": [k for k, v in model["rep_prices"].items() if v and data.get(k)],
              "outside_training_support": [k for k in KEYS
                                           if priced_units(data, k) > model["training"]["maxima"][k]],
              "priced_from_controls_only": [k for k in model["training"]["walk_only"] if priced_units(data, k)]}
    if limit_ms is not None:
        limit_ns = limit_ms * 1_000_000
        result.update(limit_ms=limit_ms, simulated_over_limit=ns > limit_ns,
                      development_band_straddles_limit=low <= limit_ns < high)
    return result


def _simulate(data, frozen, limit_ms):
    """Use the price table already verified by read_model for the whole stream."""
    require(isinstance(data, dict), "expected a JSON report")
    if "limit_ms" in data:
        annotated = uint(data["limit_ms"], "limit_ms")
        require(annotated > 0, "time limit must be positive")
        if limit_ms is None:
            limit_ms = annotated

    # Fully validate the execution and price only the work counters before
    # using any output evidence. A time comparison alone cannot attest to AC.
    result = _predict(data, frozen, FROZEN_SHA256, limit_ms)
    if limit_ms is None:
        return result
    if "work_measurement_execution" in data:
        matched = data["work_measurement_execution"].get("output_matches")
        if matched is None:
            return result
        completed = "Accepted" if matched else "Wrong Answer"
    elif ("work_measurement_observation" in data and
          data["work_measurement_observation"]["output_check"] == "expected_output"):
        # After a native CPU stop the worker verifies the replay against
        # expected stdout, since the primary may have produced nothing.
        completed = "Accepted"
    elif (("work_measurement" in data or "work_measurement_observation" in data)
          and data.get("verdict_source") in ("stdout", "file_output")
          and data.get("status") in ("Accepted", "Wrong Answer")):
        completed = data["status"]
    else:
        return result
    for estimate in (result, result["worker_projection"]):
        estimate["simulated_verdict"] = "Time Limit Exceeded" if estimate["simulated_over_limit"] else completed
    return result


def stable_deadlines(rows, estimates, *, margin_pct=10):
    """Test whole-ms limits bracketing the median by at least the given margin.

    Round the tight limit down and the generous one up. Compare only
    when all reference readings agree at both limits, as at an uncensored
    CPU-time check. The boundary itself is a pass.
    """
    require(type(margin_pct) is int and 0 < margin_pct < 100, "invalid deadline margin")
    for row, prediction in zip(rows, estimates, strict=True):
        samples = row["gce_samples_ns"]
        twice = native.twice_median(samples)
        tight_ms = (100 - margin_pct) * twice // 200_000_000
        loose_ms = -(-(100 + margin_pct) * twice // 200_000_000)
        if not tight_ms or min(samples) <= tight_ms * 1_000_000 or max(samples) > loose_ms * 1_000_000:
            continue
        yield int(prediction), tight_ms, loose_ms


def integer_limits(rows, estimates, *, margin_pct=10):
    n = low = high = 0
    for prediction, tight_ms, loose_ms in stable_deadlines(rows, estimates, margin_pct=margin_pct):
        n += 1
        measured_ms = (prediction + 999_999) // 1_000_000
        low += measured_ms <= tight_ms
        high += measured_ms > loose_ms
    return {"stable_inputs": n, "false_pass": low, "false_timeout": high,
            "both_correct": n - low - high}


def evaluate(rows, predictions):
    """Score precomputed predictions, without refitting in any subgroup."""
    import numpy as np

    groups = {"all": lambda r: True,
              "above_floor": lambda r: 3 * median(r["gce_samples_ns"]) > 100_000_000,
              "at_least_100ms": lambda r: median(r["gce_samples_ns"]) >= 100_000_000}
    for key in ("language", "panel", "split", "category"):
        for label in sorted({r[key] for r in rows if key in r}):
            groups[key + "_" + label] = lambda r, k=key, v=label: r.get(k) == v
    result = {}
    work = list(map(features, rows))
    target = np.array([median(r["gce_samples_ns"]) for r in rows])
    for name, estimates in predictions.items():
        require(len(estimates) == len(rows), "missing predictions")
        pred = np.array(estimates)
        result[name] = {k: native.metric(rows, pred / 1e6, test) for k, test in groups.items()
                        if any(map(test, rows))}
        result[name]["integer_ms_limits"] = integer_limits(rows, pred)
        result[name]["other_integer_margins_pct"] = {
            str(pct): integer_limits(rows, pred, margin_pct=pct) for pct in (5, 20, 30, 50)
        }
        # Several inputs of one implementation can all fail for the
        # same reason. Count affected problems as well as individual rows.
        ratio = pred / target
        by_problem = {}
        for row, observed in zip(rows, ratio):
            by_problem.setdefault(row["problem"], []).append(float(observed))
        # Few-input and many-input problems each get one vote, just
        # as in penalty selection. A miss can still affect an entire
        # family, so also report the stricter all-inputs count.
        rates = [sum(.7 <= x <= 1.3 for x in group) / len(group) for group in by_problem.values()]
        result[name]["problem_summary"] = {
            "n": len(by_problem),
            "mean_within_30pct": round(100 * sum(rates) / len(rates), 2),
            "all_within_30pct": rates.count(1),
            "under_by_factor_two": sum(min(group) < .5 for group in by_problem.values()),
            "over_by_factor_two": sum(max(group) > 2 for group in by_problem.values()),
            "median_predicted_over_target": {k: round(median(v), 4) for k, v in sorted(by_problem.items())},
        }
        worst = np.argmax(abs(pred - target) / target)
        result[name]["worst"] = dict(case=rows[worst]["case"], predicted_ns=int(pred[worst]),
                                     reference_ns=median(rows[worst]["gce_samples_ns"]))
    paired = native.paired_cost(rows)
    return {"problems": len({r["problem"] for r in rows}), "scores": result,
            "costs": paired["costs"] if paired else None,
            "sampled_cases": {k: sum(d[k] != 0 for d in work) for k in KEYS}}


def bounds(rows):
    # Distinguish the chosen inputs from the less restrictive
    # hypothesis of a monotone rule using every observed sample count.
    def selected(r):
        f = features(r)
        selected_keys = (*KEYS, "write_evictions", "load_delay_x4", *native.REP_LOCALITY)
        return {k: f[k] for k in selected_keys if k in f}

    def check(extract, **opts):
        return {k: v for k, v in native.conflicts(rows, extract=extract, **opts).items()
                if k != "chains"}

    return {name: {"within_30pct_or_10ms": check(extract), "within_30pct": check(extract, floor_ms=0),
                   "both_relative_limits": check(extract, deadlines=True)}
            for name, extract in (("work_locality", native.features), ("selected", selected),
                                  ("all", native.all_features))}


def controls(engine):
    """Join registered traversals to native CPU and archived AC/TLE labels."""
    if __package__:
        from . import analyze
    else:
        import analyze

    run = analyze.read(HERE / "results.json")
    meta = run["meta"]
    require(meta["clock"] is True and meta["client_options"] == ["-rep_bytes"]
            and meta["aslr_disabled"] is True and meta["successor"] == "registered"
            and type(meta["repeats"]) is int and meta["repeats"] == 7
            and meta["sha256"]["v14"] == engine["v14"]
            and meta["sha256"]["v15"] == engine["client"]
            and meta["sha256"]["drrun"] == engine["drrun"], "incompatible controls")
    times, labels = {}, {}
    for name, cell in analyze.evidence(run["cases"]):
        if "cpu_us" in cell:
            times.setdefault(name, []).extend(1000 * t for t in cell["cpu_us"]["native"])
        else:
            labels.setdefault(name, []).extend(cell["native_over_limit"])
    require(len(times) == 6 and all(len(t) == 12 for t in times.values()), "missing walk readings")
    require(len(labels) == 15 and all(len(v) == 6 and all(type(b) is bool for b in v)
                                     for v in labels.values()), "missing native verdicts")
    results = {}
    for name in sorted(times.keys() | labels.keys()):
        rows = [r for r in run["rows"] if r["arm"] == "v15" and r["case"] == name]
        work = list(map(features, rows))
        require(sorted(uint(r["repeat"], "control repeat") for r in rows) == list(range(meta["repeats"]))
                and all(d == work[0] for d in work), "incomplete or unstable control work")
        case = run["cases"][name]
        results[name] = dict(rows[0], problem="successor", binary_sha256=case["binary"],
                             input_sha256=case["stdin"], gce_samples_ns=times.get(name),
                             native_over_limit=labels.get(name))
    return results


def calibration_walks(engine):
    registered = controls(engine)
    return [registered[k] for k in CALIBRATION_WALKS]


def walks(model):
    estimates, verdicts, tested = {}, [], []
    for name, row in controls(model["engine"]).items():
        estimate = estimate_ns(features(row), model)
        if row["native_over_limit"] is not None:
            verdicts.extend((exceeded, estimate > 96_000_000) for exceeded in row["native_over_limit"])
        else:
            reference = int(median(row["gce_samples_ns"]))
            if name not in CALIBRATION_WALKS:
                tested.extend((t > 96_000_000, estimate > 96_000_000) for t in row["gce_samples_ns"])
            estimates[name] = dict(calibration=name in CALIBRATION_WALKS,
                                   predicted_ns=estimate, reference_ns=reference,
                                   error_pct=round(100 * (estimate / reference - 1), 2))
    return {"walks": estimates, "archived_96ms": verdict_errors(verdicts),
            "two_unfitted_walks_synthetic_96ms": verdict_errors(tested)}


def verdict_errors(verdicts):
    return {"n": len(verdicts), "native_timeouts": sum(a for a, _ in verdicts),
            "false_pass": sum(a and not b for a, b in verdicts),
            "false_timeout": sum(not a and b for a, b in verdicts)}


def deadline_distances(samples):
    """Summarize the fixed predictions by distance to the effective integer deadline."""
    edges = (5, 10, 20, 30)
    groups = {str(edge): [] for edge in edges}
    groups["over_30"] = []
    for ns, ms, actual in samples:
        limit = ms * 1_000_000
        gap = 100 * abs(ns - limit)
        key = next((str(edge) for edge in edges if gap <= edge * limit), "over_30")
        groups[key].append((actual, ns > limit))
    return {key: verdict_errors(pairs) for key, pairs in groups.items()}


def stability(model):
    """Quantify the effect of repeated runs and address layout on the estimate."""
    if __package__:
        from . import repeat
    else:
        import repeat

    initial = native.load(HERE / "fresh128.jsonl", "fresh")
    others = json.loads(gzip.decompress((HERE / "repeats.json.gz").read_bytes()))
    repeat.replay(initial, others)
    engine, randomized = capture(HERE / "aslr128.jsonl", "fresh", randomized=True)
    require(engine == model["engine"], "different ASLR client")

    repeated = [initial[1], *(sorted(rows, key=lambda r: r["case"]) for _, rows in others)]
    return variability(repeated, randomized, model, lambda r: r["problem"] == "parallel-divisor-interval")


def variability(repeated, randomized, model, threaded):
    """Measure ranges from paired repeats. Thread labels never enter pricing."""
    def summary(trials, multi):
        observed = []
        for group in zip(*trials, strict=True):
            require(len({r["request_sha256"] for r in group}) == 1, "unpaired repeat")
            if threaded(group[0]) != multi:
                continue
            work = list(map(features, group))
            estimates = [estimate_ns(d, model) for d in work]
            observed.append((len({d["instructions"] for d in work}) > 1,
                             any(d != work[0] for d in work),
                             max(estimates) - min(estimates),
                             100 * (max(estimates) - min(estimates)) / estimates[0]))
        instructions, work, delta, pct = zip(*observed)
        return {"n": len(delta), "instructions_changed": sum(instructions), "work_changed": sum(work),
                "estimate_changed": sum(d > 0 for d in delta), "max_ns": max(delta),
                "median_pct": round(median(pct), 5), "max_pct": round(max(pct), 5)}

    return {key: {"single_thread": summary(rs, False), "multithread": summary(rs, True)}
            for key, rs in (("five_fixed_runs", repeated), ("randomized_vs_fixed", [repeated[0], randomized]))}


def challenge(model):
    engine, train = training()
    require(model == calibrate(engine, train), "prices do not match the training capture")
    anchors = calibration_walks(engine)
    comparisons = {"work": WORK, "with_locality": (*WORK, "serial_pairs", "parallel_pairs",
                                                     "serial_far", "parallel_far"),
                   "without_pressure": tuple(k for k in KEYS if k != "pressure_x128"),
                   "ordinary": KEYS}
    cv = {name: fit(train, keys, anchors=anchors, cross_fit=True)[1] for name, keys in comparisons.items()}
    return {"model_sha256": fingerprint(model), "development_folds": evaluate(train, cv),
            "bounds": bounds(train), "walk_controls": walks(model), "stability": stability(model)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--fit", action="store_true", help="fit 984 native cases and eight calibration walks")
    action.add_argument("--report", metavar="FILE", help="estimate a v15 or v15r1 JSON report, or use - for stdin")
    parser.add_argument("--jsonl", action="store_true", help="read and print one complete JSON result per line")
    parser.add_argument("--limit-ms", type=int, help="override the optional limit_ms per report with a positive CPU deadline")
    args = parser.parse_args()
    if args.limit_ms is not None and args.report is None:
        parser.error("--limit-ms requires --report")
    if args.jsonl and args.report is None:
        parser.error("--jsonl requires --report")
    try:
        if args.fit:
            result = calibrate(*training())
        elif args.report is not None:
            model = read_model()
            source = nullcontext(sys.stdin.buffer) if args.report == "-" else Path(args.report).open("rb")
            with source as stream:
                if args.jsonl:
                    line = 0
                    for line, raw in enumerate(stream, 1):
                        try:
                            row = decode_report(raw)
                            result = _simulate(row, model, args.limit_ms)
                        except (ValueError, TypeError, KeyError, RecursionError) as error:
                            raise ValueError(f"line {line}: {error}") from error
                        print(json.dumps(result, separators=(",", ":"), allow_nan=False))
                    require(line, "empty report stream")
                    return
                result = _simulate(decode_report(stream.read()), model, args.limit_ms)
        else:
            result = challenge(read_model())
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
