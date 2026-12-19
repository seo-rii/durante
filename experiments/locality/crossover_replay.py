"""Compare one ordinary estimate with matching native runs on a local Aonohako worker.

Replay the final 187 registered requests. Three triplets each contain two
native executions and one ordinary execution. Only the first ordinary
report predicts CPU time. All nine runs enter the cost comparison. Fresh
native runs at integer deadlines provide verdicts, never training labels.
"""
import argparse
from collections import Counter
from fractions import Fraction
from functools import cache
import gzip
import json
from pathlib import Path
from statistics import median
import sys

from . import contest, default_model as model, long_worker as worker, observations, peer, revision
from . import transfer_replay as transfer, validation, worker_replay
from collect import require, uint


ARCHIVE = model.HERE / "crossover-replay.json.gz"
ORDINARY = "4c9243dbfa85412991aac68d1a69d4f1715d59a0d41740f855eb4162884fcb27"
NATIVE = "5bc8e82c529e41b1cbfe43ef920572db9fa4ccef2eb14e1a875e259cef89b88a"


def verify_packets(data, path, *, offset=worker.CROSSOVER_START, count=transfer.COUNT, expected=transfer.REQUESTS):
    """At capture time bind every limit, including derived requests, to its complete HTTP body."""
    with gzip.open(path, "rb") as source:
        hashes = []
        for index, line in enumerate(source):
            require(line.endswith(b"\n"), "truncated crossover packet")
            body = line[:-1]
            request_digest = cache(worker.digest)
            hashes.append(request_digest(body))
            if index < offset:
                continue
            group = data["rows"][index - offset]
            samples = []
            for (arm, limit, request), trial in zip(worker.crossover_requests(index, body, samples),
                                                    group["trials"], strict=True):
                receipt = trial["receipt"]
                require(trial["arm"] == arm and trial["limit_ms"] == limit
                        and receipt["request_sha256"] == request_digest(request), "different crossover request")
                if arm == "native":
                    samples.append(receipt["result"]["cpu_time_ns"])
    require(len(hashes) == count and model.fingerprint(hashes) == expected,
            "different crossover registration")


def checked_trial(spec, trial, arm, limit, seen):
    elapsed = uint(trial["elapsed_ns"], "HTTP exchange")
    row = trial["receipt"]
    require(elapsed > 0 and set(row) == {"request_sha256", "sse_sha256", "stdout_sha256", "result"}
            and all(worker.valid_digest(row[k]) for k in row if k != "result"), "invalid crossover receipt")
    require(row["sse_sha256"] not in seen, "reused crossover response")
    seen.add(row["sse_sha256"])
    result = row["result"]
    require(not result.get("stderr") and "stdout" not in result and "work_measurement_observation" not in result,
            "wrong crossover result")
    _, cpu, _ = observations.cpu_sample(result)
    # Output was hashed before packing. Check the same AC/TLE and
    # accounting contract as the long worker without retaining stdout.
    worker.receipt(dict(case=spec["case"], expected_stdout=spec["expected_sha256"]), arm, limit,
                   dict(result, stdout=row["stdout_sha256"]))
    return row, cpu, elapsed


def check_group(spec, group, index, frozen, seen):
    require(set(group) == {"index", "trials"} and uint(group["index"], "index") == index,
            "different crossover order")
    samples, estimates = [], []
    requests, votes, costs = {}, {}, {"native": [], "metered": []}
    expected = spec["expected_sha256"]
    require(expected == spec.get("oracle_sha256", expected), "crossover requires a correct reference")
    for (arm, limit), trial in zip(worker.crossover_schedule(index, samples), group["trials"], strict=True):
        require(set(trial) == {"arm", "limit_ms", "elapsed_ns", "receipt"} and trial["arm"] == arm
                and uint(trial["limit_ms"], "limit") == limit, "different crossover schedule")
        row, cpu, elapsed = checked_trial(spec, trial, arm, limit, seen)
        sha = row["request_sha256"]
        require(sha == requests.setdefault(arm, sha), "changed request within a crossover arm")
        result = row["result"]
        if arm in costs:
            costs[arm].append((cpu, elapsed))
        if arm == "native":
            samples.append(cpu)
        elif arm == "metered":
            work = worker_replay.checked_work(spec, row, frozen)
            estimates.append(model.estimate_ns(model.features(work), frozen))
        else:
            votes.setdefault(limit, Counter())[result["status"]] += 1
    require(len(requests) == len(set(requests.values())), "same request across crossover arms")
    cells = [dict(limit_ms=ms, native=statuses,
                  predicted=contest.TLE if estimates[0] > ms * 1_000_000 else contest.AC)
             for ms, statuses in votes.items()]
    # Report individual medians. A slow machine or an instrumentation
    # outlier must never affect which prediction is compared to the votes.
    return dict(case=spec["case"], native_request=requests["native"],
                ordinary_request=requests["metered"], references=samples, estimates=estimates, cells=cells,
                costs={arm: [median(t) for t in zip(*pairs)] for arm, pairs in costs.items()})


def compare(rows):
    samples = [dict(gce_samples_ns=row["references"]) for row in rows]
    timing = peer.compare(samples, [row["estimates"][0] for row in rows])
    cells = [cell for row in rows for cell in row["cells"]]
    cost = {}
    for column, name in enumerate(("cpu", "http")):
        plain, meter = ([row["costs"][arm][column] for row in rows] for arm in ("native", "metered"))
        cost[name] = dict(native_ns=sum(plain), metered_ns=sum(meter), ratio=sum(meter) / sum(plain),
                          median_extra_ms=median(b - a for a, b in zip(plain, meter, strict=True)) / 1e6)
    changes = [max(r["estimates"]) - min(r["estimates"]) for r in rows]
    flips = sum(min(r["estimates"]) <= c["limit_ms"] * 1_000_000 < max(r["estimates"])
                for r in rows for c in r["cells"] if len(c["native"]) == 1)
    return dict(timing=timing, costs=cost, verdicts=contest.totals(cells),
                same_estimate=changes.count(0), max_change_ns=max(changes), unanimous_flips=flips)


def reference_checks(rows, specs):
    """Separate transfer of the clock from work estimation at identical deadlines.

    The three CPU times compared here are descriptive baselines. Only the
    fresh, limited native executions decide whether a limit timed out.
    Multipliers are optimistic bounds computed after scoring.
    """
    clocks = {"milan_first": [], "milan_repeat": [], "local": []}
    ratios, scaled, estimates = [], [], []
    for row, spec in zip(rows, specs, strict=True):
        target = model.native.twice_median(row["references"])
        first = model.native.twice_median(spec["gce_samples_ns"])
        repeat = model.native.twice_median(spec["peer_samples_ns"])
        ratios.append(target / first)
        estimates.append(2 * row["estimates"][0])
        for cell in row["cells"]:
            if len(cell["native"]) != 1:
                continue
            actual = contest.TLE in cell["native"]
            ms = cell["limit_ms"]
            for arm, reading in (("milan_first", first), ("milan_repeat", repeat), ("local", target)):
                clocks[arm].append((actual, reading > 2_000_000 * ms))
            scaled.append((row["estimates"][0], ms, actual))
    references = [model.native.twice_median(r["references"]) for r in rows]
    agreed = [a[1] == b[1] for a, b in zip(clocks["milan_first"], clocks["milan_repeat"], strict=True)]
    wrong = [actual != (ns > ms * 1_000_000) for ns, ms, actual in scaled]
    # Keep paired errors on the same limited requests. An accurate estimate
    # of Milan time can still give a wrong local decision.
    shared = sum(miss and same and actual != predicted
                 for miss, same, (actual, predicted) in zip(wrong, agreed, clocks["milan_first"], strict=True))
    # The same first estimate supplies both comparisons. The local median
    # uses the six ample runs. Only the actual deadline votes enter scaled.
    frozen = model.read_model()
    covered = validation.band_coverage([dict(gce_samples_ns=r["references"]) for r in rows],
                                       [r["estimates"][0] for r in rows], frozen)
    return dict(local_over_milan_median=median(ratios), local_slower=sum(q > 1 for q in ratios),
                development_p95_band=covered, by_development_band=contest.band_counts(scaled, frozen),
                at_local_limits={arm: model.verdict_errors(votes) for arm, votes in clocks.items()},
                errors_shared_by_estimate_and_both_milan_medians=shared,
                scale_bounds=dict(max_within_30pct=worker.scale_coverage(references, estimates, 30),
                                  **contest.scale_bounds(scaled)))


def prior_scale():
    """One diagnostic factor from four older runs of two different guests.

    Reduce each input to one median of four native medians. Only the
    first schedule supplies an estimate. The new programs, reference
    times, deadlines and outcomes have no part in selecting the factor.
    """
    frozen = model.read_model()
    paths = (worker.ARCHIVE, worker.REPEAT, *worker.OTHER_CORE)
    groups = [worker.validate(revision.read(path)) for path in paths]
    factors = []
    for series in zip(*groups, strict=True):
        require(len({r["case"] for r in series}) == 1, "unmatched older schedules")
        ns = model.estimate_ns(series[0]["features"], frozen)
        factors.append(median(Fraction(model.native.twice_median(r["samples"]), 2 * ns) for r in series))
    factor = median(factors)
    require(len(factors) == 48 and factor == Fraction(17510820399499000, 11312520844997531),
            "different prior local calibration")
    return factor


def rescaled(rows, factor):
    """A comparator, kept separate from the unmodified single-run estimates."""
    estimates, cells = [], []
    for row in rows:
        ns = row["estimates"][0] * factor.numerator
        prediction = (ns + factor.denominator // 2) // factor.denominator
        estimates.append(prediction)
        for cell in row["cells"]:
            verdict = contest.TLE if prediction > cell["limit_ms"] * 1_000_000 else contest.AC
            cells.append(dict(cell, predicted=verdict))
    timing = peer.compare([dict(gce_samples_ns=r["references"]) for r in rows], estimates)
    return dict(factor=float(factor), timing=timing, verdicts=contest.totals(cells))


def checked_rows(data, specs, *, offset, count, ordinary, native):
    require(set(data) == {"meta", "rows"} and len(data["rows"]) == count, "incomplete crossover")
    frozen = model.read_model()
    seen = set()
    rows = [check_group(spec, group, index, frozen, seen)
            for index, (spec, group) in enumerate(zip(specs, data["rows"], strict=True), offset)]
    header = dict(meta=data["meta"], rows=[dict(request_sha256=r["ordinary_request"]) for r in rows])
    worker_replay.check_header(header, count=count, requests=ordinary)
    require(model.fingerprint([r["native_request"] for r in rows]) == native, "different native crossover requests")
    result = dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen),
                  host=data["meta"], launches=len(seen), all=compare(rows),
                  prior_local_scale=rescaled(rows, prior_scale()))
    return rows, result


def score(data):
    specs = [r for panel, rows, _ in transfer.registered() if panel in transfer.THIRD for r in rows]
    rows, result = checked_rows(data, specs, offset=worker.CROSSOVER_START, count=worker.CROSSOVER_COUNT,
                                ordinary=ORDINARY, native=NATIVE)
    result["all"]["reference_checks"] = reference_checks(rows, specs)
    # Group by the original first Milan boot. Keep group membership fixed
    # as local CPU speeds and actual native deadline outcomes change.
    for key, short in (("below_10ms", True), ("at_least_10ms", False)):
        group, labels = zip(*((row, spec) for row, spec in zip(rows, specs, strict=True)
                              if (median(spec["gce_samples_ns"]) < 10_000_000) == short))
        result[key] = compare(group)
        result[key]["reference_checks"] = reference_checks(group, labels)
    return result


def read_capture(path, pins, requests=None, **registration):
    """Installed receipts must match the full checked capture, including derived limits."""
    data = revision.read(path)
    checksum = model.fingerprint(data)
    # Keep the installed schedule's own identity even when its final
    # component is a symlink to a different installed capture.
    installed = path.parent.resolve() / path.name
    key = installed if installed in pins else path.resolve()
    if key in pins:
        require(checksum == pins[key], "different crossover archive")
    elif not requests and checksum not in pins.values():
        print("Unregistered archive. Supply --requests to check the derived deadline bodies.", file=sys.stderr)
    if requests:
        verify_packets(data, requests, **registration)
    return data


ARCHIVE_PINS = {ARCHIVE: "fb422e78a572d3c829546523614aed8e0951dae643822a06a470841f9056e155"}


def registered_score():
    return score(read_capture(ARCHIVE, ARCHIVE_PINS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.pack:
        if not args.requests or args.archive.exists():
            parser.error("supply the registered --requests and a new archive path")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
        verify_packets(data, args.requests)
    else:
        data = read_capture(args.archive, ARCHIVE_PINS, args.requests)
    result = score(data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
