"""Score full Aonohako durante-reference collections with frozen ordinary prices."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
from statistics import median

from . import default_model as model, observations
from .reference_screen import MS, native_gates, twice_median, whole_ms_gap
from collect import require, uint

ARCHIVE = model.HERE / "triplets.json.gz"
# Sorted reference registrations from CorpusProfile.workloads(false) at
# ae132261. Bind every original source, input and oracle before reading results.
REGISTRATIONS = {
    "cpp-reference-v1": ("CPP20", "cpp", "784a6066eee95bfa14527cc85ee5e80e15d1cbffdca013bb40081a1d0b2ebedc"),
    "runtime-reference-v1": ("RUST2024", "native", "20cfbb29384ee158487a339ba2c6d0e9f662b114f7e289f63d23ea18916f23c4"),
    "rust-long-reference-v1": ("RUST2024", "native", "e9ec5984273c6d04b379816ea904a32a75b9b5fcdf8679971bd8a1871a0f47ba"),
}
IDENTITY = ("workload_id", "scale", "split", "source_sha256", "input_sha256", "expected_sha256")
PHASES = ("native_before", "metered", "native_after")
HEADER = {"schema", "corpus_id", "smoke", "complete", "started_at", "runtime_image", "source_language",
          "dispatch_profile", "runner_sha256", "environment", "repetitions", "native_limits",
          "metered_limits", "samples"}


def cases(data):
    require(isinstance(data, dict) and data.keys() == HEADER and uint(data["schema"], "schema") == 1
            and data["complete"] is True and data["smoke"] is False and data["dispatch_profile"] == "default",
            "expected a complete ordinary reference collection")
    corpus = data["corpus_id"]
    require(isinstance(corpus, str) and corpus in REGISTRATIONS, "unknown reference corpus")
    lang, family, digest = REGISTRATIONS[corpus]
    repeats = uint(data["repetitions"], "repetitions")
    env = data["environment"]
    require(3 <= repeats <= 9 and isinstance(data["samples"], list) and len(data["samples"]) == 15 * repeats
            and isinstance(env, dict) and env.get("runtime_family") == family
            and data["source_language"] == env.get("source_language") == lang
            and env.get("os") == "linux" and env.get("arch") == "amd64"
            and all(isinstance(env.get(k), str) and env[k] for k in ("cpu_model", "kernel", "compiler_version"))
            and isinstance(data["runner_sha256"], str) and re.fullmatch("[0-9a-f]{64}", data["runner_sha256"])
            and isinstance(data["runtime_image"], str) and re.fullmatch("sha256:[0-9a-f]{64}", data["runtime_image"]),
            "incompatible reference host or repetitions")
    limits, raw = data["native_limits"], data["metered_limits"]
    require(isinstance(raw, dict) and isinstance(limits, dict)
            and uint(raw.get("cpu_time_ms"), "raw CPU limit") >= 10_000
            and uint(raw.get("wall_time_ms"), "raw wall limit") >= 30_000
            and model.exact_object(limits, dict(time_ms=10_000, wall_time_ms=30_000,
                                                memory_mb=uint(raw.get("memory_mb"), "raw memory"))),
            "incompatible native limits")
    manifests, binaries, groups = {}, {}, defaultdict(dict)
    for row in data["samples"]:
        require(isinstance(row, dict) and row.keys() == {*IDENTITY, "binary_sha256", "repetition", *PHASES},
                "incomplete reference triplet")
        name, binary = row["workload_id"], row["binary_sha256"]
        key = name, uint(row["scale"], "scale")
        n = uint(row["repetition"], "repetition")
        entry = [row[k] for k in IDENTITY]
        require(isinstance(name, str) and isinstance(binary, str) and re.fullmatch("[0-9a-f]{64}", binary)
                and binaries.setdefault(name, binary) == binary and manifests.setdefault(key, entry) == entry
                and 1 <= n <= repeats and n not in groups[key], "changed registration or duplicate repetition")
        groups[key][n] = row
    # The exact total and unique, in-range indices imply full coverage.
    require(model.fingerprint(sorted(manifests.values())) == digest, "changed reference inputs")
    return groups


def receipt(row, limits, *, metered=False):
    _, ns, _ = observations.cpu_sample(row)
    model.check_keys(row, optional=("process_cpu_time_ms", "stdout_truncated", "stderr_truncated"),
                     forbidden={"score", "work_measurements", "work_measurement_observation",
                                "work_measurement_confirmation"})
    uint(row.get("time_ms"), "elapsed time")
    uint(row.get("memory_kb"), "memory")
    uint(row.get("process_cpu_time_ms", 0), "process CPU time")
    require(row.get("stdout_truncated", False) is False and row.get("stderr_truncated", False) is False,
            "truncated reference output")
    require(uint(row.get("exit_code"), "exit code") == 0 and uint(row.get("wall_time_ms"), "wall time")
            <= limits["wall_time_ms"] and ns <= limits["cpu_time_ms" if metered else "time_ms"] * MS,
            "inconsistent reference execution")
    if metered:
        require(row.get("status") == "Container Initialization Failed"
                and row.get("verdict_source") == "durante_complete", "expected complete diagnostic")
    else:
        require(row.get("status") == "Accepted" and row.get("verdict_source") == "stdout"
                and not any(k.casefold().startswith("work_measurement") for k in row), "unexpected native response")
    return ns


def stable(values):
    # The .1% work spread limit is inclusive. All-zero counters pass.
    return (max(values) - min(values)) * 1000 <= (twice_median(values) + 1) // 2


def evaluate(samples, data, frozen):
    estimates, readings, metered = [], [], []
    counters = defaultdict(list)
    lang = data["source_language"]
    limits, raw = data["native_limits"], data["metered_limits"]
    envelope = dict(authority="diagnostic_only", state="complete", raw_limits=raw, nominal_limits=limits,
                    output_matches=True, termination_source="stdout")
    for row in samples:
        readings.extend(receipt(row[k], limits) for k in ("native_before", "native_after"))
        result = row["metered"]
        require(isinstance(result, dict) and model.exact_object(result.get("work_measurement_execution"), envelope),
                "different diagnostic limits or output comparison")
        work = result.get("work_measurement")
        require(isinstance(work, dict) and isinstance(work.get("installation"), dict)
                and work["installation"].get("client_sha256") == model.NEW_CLIENT
                and result.get("lang", lang) == lang, "incompatible measurement")
        prediction = model.predict(dict(result, lang=lang), frozen)
        estimates.append(prediction["estimated_cpu_ns"])
        metered.append(receipt(result, raw, metered=True))
        for key, count in model.exact_progress(work).items():
            counters[key].append(count)
        counters["rep_bytes"].append(work["rep_bytes"])

    target, long_enough, steady = native_gates(readings)
    worst = max(abs(ns - target) for ns in estimates)
    # The default Aonohako fit checks instructions and total REP bytes.
    # Our prices also depend on the partition, so report its spread separately.
    work = stable(counters["instructions"]) and stable(counters["rep_bytes"])
    split = stable(counters["movs_bytes"]) and stable(counters["stos_bytes"])
    return dict(native_median_ns=target, metered_median_ns=(twice_median(metered) + 1) // 2,
                estimated_ns=estimates, worst_error_pct=round(worst * 100 / target, 2),
                native_gates=long_enough and steady, work_gates=work, partition_gates=split,
                stable_estimates=stable(estimates), within_20pct=worst * 5 <= target,
                within_30pct=10 * worst <= 3 * target,
                missed=whole_ms_gap(max(estimates), min(readings)),
                early=whole_ms_gap(max(readings), min(estimates)))


def score(data):
    groups = cases(data)
    frozen = model.read_model()
    rows = []
    for (name, scale), entries in sorted(groups.items()):
        trial = evaluate([entries[i] for i in sorted(entries)], data, frozen)
        rows.append(dict(workload=name, scale=scale, **trial))
    flags = ("native_gates", "work_gates", "partition_gates", "stable_estimates", "within_20pct", "within_30pct",
             "missed", "early")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                corpus=data["corpus_id"], cpu=data["environment"]["cpu_model"], n=len(rows),
                repetitions=data["repetitions"], cases=rows,
                median_worst_error_pct=median(r["worst_error_pct"] for r in rows),
                metered_over_native=round(sum(r["metered_median_ns"] for r in rows) /
                                          sum(r["native_median_ns"] for r in rows), 4),
                numeric_gates=sum(r["native_gates"] and r["work_gates"] and r["partition_gates"]
                                  and r["within_20pct"] for r in rows),
                **{key: sum(r[key] for r in rows) for key in flags})


def archived():
    data = model.decode_report(gzip.decompress(ARCHIVE.read_bytes()))
    require(isinstance(data, dict) and data.keys() == REGISTRATIONS.keys()
            and all(d["corpus_id"] == k for k, d in data.items()), "incomplete reference archive")
    return {k: score(d) for k, d in data.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", nargs="?", type=Path, help="a full Aonohako dataset.json")
    args = parser.parse_args()
    try:
        result = score(model.decode_report(args.dataset.read_bytes())) if args.dataset else archived()
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
