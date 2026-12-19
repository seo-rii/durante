"""Post-hoc working-set check on a historical, standalone Milan CPU panel.

Measure the whole original plan. Only the 13 holdouts have independent
wait4 rounds. The three old calibration inputs never supply prices or labels.
"""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import tarfile
import tempfile

from . import benchmark, default_model as model, independent, peer, reference_screen, revision
from collect import require, uint

ARCHIVE = model.HERE / "working-set.json.gz"
RESULTS = "results/gce-footprint-admission"
COLLECTION = "a06944828ec6f11f52baeb71835dd1355ef54ee76c319a854155ac4ac8dd4dad"
REFERENCE = "60ab1fa67879b6a6c44ac5335c9cd258b8618bbee25fc65631d08e6d7daa52a5"


def registered(name, digest):
    """Read the pinned repository artifact, including in a sparse checkout."""
    root = model.HERE.parents[1]
    path = root / "experiments" / name
    raw = path.read_bytes() if path.is_file() else subprocess.check_output(
        ["git", "-C", root, "show", "HEAD:experiments/" + name],
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1"))
    require(benchmark.sha(raw) == digest, "different working-set artifact: " + name)
    return raw


def references():
    record = model.decode_report(registered(RESULTS + "/collection.json", COLLECTION))
    platform = record["platform"]
    require(platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1,
            "different native platform")
    sources = record["input_sources_sha256"]
    plan_sha = sources["experiments/footprint_admission/plan.json"]
    plan = model.decode_report(registered("footprint_admission/plan.json", plan_sha))
    raw = registered(RESULTS + "/output.tar.xz", record["output_sha256"])
    with tarfile.open(fileobj=BytesIO(raw)) as bundle:
        def read(name):
            return bundle.extractfile("output/" + name).read()

        report = model.decode_report(read("summary.json"))
        require(report["plan_sha256"] == plan_sha and report["affinity"] == [1]
                and report["cgroup_cpus"] == "1" and plan["native_rounds"] == 9,
                "different CPU or plan")
        rows = []
        for case in plan["cases"]:
            name, stdin = case["program"], case["stdin"].encode()
            source = "shape_calibration" if name == "window" else "calibrated_limits"
            key = benchmark.sha(stdin)
            require(read("inputs/" + key) == stdin, "different native input")
            rows.append(dict(case=case["case_id"], problem=name, cohort=case["cohort"],
                             source_sha256=sources[f"experiments/{source}/{name}.cpp"],
                             binary_sha256=case["binary_sha256"], stdin=case["stdin"], input_sha256=key,
                             expected_sha256=benchmark.sha(case["stdout"].encode()),
                             limits_ms=case["limits_ms"], gce_samples_ns=[]))
        held = sorted((r for r in rows if r["cohort"] != "calibration"),
                      key=lambda r: benchmark.sha(r["case"].encode()))
        # Holdout order rotates by one position in each registered round.
        schedule = ((i + 1, r) for i in range(9) for r in held[i:] + held[:i])
        for index, ((rep, row), trial) in enumerate(zip(schedule, report["native"], strict=True)):
            folder = f"native/{index:03d}/"
            ns = 1000 * sum(uint(trial[k], k) for k in ("user_us", "sys_us"))
            require((trial["sequence"], trial["round"], trial["case_id"]) == (index, rep, row["case"])
                    and ns == trial["cpu_ns"] > 0 and not read(folder + "stderr")
                    and trial["stdout_sha256"] == row["expected_sha256"] == benchmark.sha(read(folder + "stdout")),
                    "wrong native trial")
            row["gce_samples_ns"].append(ns)
    require(model.fingerprint(rows) == REFERENCE, "different working-set reference")
    return rows


def inputs(rows, directory):
    binaries = {}
    for row in rows:
        name = row["problem"]
        if name not in binaries:
            binaries[name] = (directory / name).read_bytes()
        require(benchmark.sha(binaries[name]) == row["binary_sha256"], "wrong working-set ELF")
        yield row, binaries[name], row["stdin"].encode()


def identity():
    return dict(engine=revision.engine(), source=model.NEW_SOURCE, model_sha256=model.FROZEN_SHA256,
                collection_sha256=COLLECTION, clock=True, aslr_disabled=True, client_options=benchmark.CLIENT)


def capture(args, rows):
    cases = list(inputs(rows, args.binaries))
    os.sched_setaffinity(0, {args.cpu})
    clients = {"v14": args.v14, "v15": args.client}
    independent.verify_installation(args, clients, revision.engine())
    with tempfile.TemporaryDirectory() as tmp:
        measured = revision.measure(args, Path(tmp), clients, cases)
    independent.verify_installation(args, clients, revision.engine())
    host = benchmark.overhead.host_identity(args.cpu)
    return dict(meta=identity(), host=host["cpu"]["model name"], cpu=args.cpu,
                reference=rows, measured=measured)


def validate(data):
    require(model.exact_object(data["meta"], identity()) and uint(data["cpu"], "cpu") >= 0
            and isinstance(data["host"], str) and data["host"], "different working-set capture")
    require(model.fingerprint(data["reference"]) == REFERENCE, "different working-set reference")
    return revision.attach(data["reference"], data["measured"])


def deadlines(rows, estimates):
    """Replay CPU thresholds against completed runs, without enforcing a timeout."""
    results = {k: dict(n=0, correct=0, missed_timeouts=0, false_timeouts=0)
               for k in ("majority", "unanimous")}
    for row, ns in zip(rows, estimates, strict=True):
        samples = row["gce_samples_ns"]
        for limit in row["limits_ms"]:
            boundary = limit * 1_000_000
            late = sum(t > boundary for t in samples)
            actual, predicted = late * 2 > len(samples), ns > boundary
            for group, counts in results.items():
                if group == "unanimous" and 0 < late < len(samples):
                    continue
                counts["n"] += 1
                counts["correct"] += predicted == actual
                counts["missed_timeouts"] += actual and not predicted
                counts["false_timeouts"] += predicted and not actual
    return results


def scaling(rows, estimates):
    """Vary table entries with operation count and query mode held fixed."""
    groups = {}
    for row, ns in zip(rows, estimates, strict=True):
        size, *rest = map(int, row["stdin"].split())
        key = row["binary_sha256"], tuple(rest)
        groups.setdefault(key, []).append(dict(case=row["case"], entries=size,
                                               native_ns=median(row["gce_samples_ns"]), predicted_ns=ns))
    return [dict(operations=params[0], points=sorted(group, key=lambda r: r["entries"]))
            for (_, params), group in groups.items() if len(group) > 1]


def score(data, *, baseline=None):
    measured = validate(data)
    rows = [r for r in measured if r["cohort"] != "calibration"]
    prices = model.read_model()
    estimates = [model.estimate_ns(model.features(r), prices) for r in rows]
    result = dict(post_hoc=True, measured=len(measured), calibration_excluded=len(measured) - len(rows),
                  all=peer.compare(rows, estimates), matched_sizes=scaling(rows, estimates),
                  reference_screen=reference_screen.screen(rows, estimates),
                  cpu_deadlines=deadlines(rows, estimates))
    if baseline is not None:
        result["work"] = peer.compare(rows, [model.estimate_ns(model.features(r), baseline) for r in rows])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    for name in ("binaries", "drrun", "client", "v14"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--timeout", type=int, default=900)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--capture", action="store_true")
    op.add_argument("--verify-references", action="store_true")
    args = parser.parse_args()
    if args.capture or args.verify_references:
        rows = references()
        if args.verify_references:
            if args.binaries:
                list(inputs(rows, args.binaries))
            print(REFERENCE)
            return
        if None in (args.binaries, args.cpu, args.client, args.drrun, args.v14) or args.archive.exists():
            parser.error("capture requires --binaries --cpu --client --v14 --drrun and an unused --archive")
        data = capture(args, rows)
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
