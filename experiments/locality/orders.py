"""Compare three implementations on each identical input, with two native GCE boots."""
import argparse
from itertools import combinations
import json
import os
from pathlib import Path
import runpy
from statistics import median
import subprocess
import tarfile
import tempfile

from . import benchmark, default_model as model, independent, peer, revision, validation
from collect import require, uint

ARCHIVE = model.HERE / "orders.json.gz"
SOURCES = {"predecessor": "solve.cpp", "path_mwis": "mwis.cpp",
           "range_distinct": "queries.cpp", "string_matching": "matcher.cpp"}
NEW = {"predecessor", "path_mwis"}
BOOTS = ("primary", "repeat")
REGISTRATIONS = "8d13fca130fdc0c18eef6774213935cae407ea322d2d4d4843bff87f1a107c03"
PREPARER = "f4df3303069d73f401b27d45405bb14b0e9215c3bccc1db3a1a6af677fee81b2"
REFERENCE = "3a003acae61693515b8d03847a015927857b41d71e2ce306a15f47d579f351c0"
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def read(path):
    return model.decode_report(path.read_bytes())


def digest(path):
    return benchmark.sha(path.read_bytes())


def native(folder, phase, info, registration, plan):
    path = folder / "evidence" / (phase + ".tar.gz")
    require(info["raw_sha256"] == digest(path) and info["exit"] == 0
            and info["archive_sha256"] == registration["archive_sha256"]
            and info["platform"]["cpu_platform"] == "AMD Milan"
            and info["platform"]["threads_per_core"] == 1, "different native acquisition")
    with tarfile.open(path) as bundle:
        platform = model.decode_report(bundle.extractfile("output/platform.json").read())
        trials = [model.decode_report(line) for line in bundle.extractfile("output/trials.jsonl")]
    require(platform["boot_sha256"] == info["boot_sha256"] and platform["phase"] == phase
            and platform["cpus"] == [1] and platform["plan_sha256"] == digest(folder / "frozen.json")
            and len(trials) == registration["expected_rows"]["."], "different registration or boot")
    samples = {k: [] for k in plan["cases"]}
    for i, trial in enumerate(trials):
        require(trial["index"] == i, "out of order trial")
        if trial["arm"] != "native":
            continue
        name = trial["case"]
        cpu = sum(uint(trial[k], k) for k in ("user_us", "system_us"))
        require(cpu > 0 and cpu == trial.get("cpu_us", cpu)
                and uint(trial["exit_code"], "exit_code") == 0
                and trial["stdout_sha256"] == plan["cases"][name]["expected_sha256"], "invalid native run")
        samples[name].append(cpu * 1000)
    require(all(len(batch) == 7 for batch in samples.values()), "missing native run")
    return samples


def references(root):
    records = {name: [read(root / name / file) for file in ("registration.json", "evidence/cloud.json")]
               for name in SOURCES}
    require(model.fingerprint(records) == REGISTRATIONS, "different order registrations")
    rows = []
    for name, (reg, cloud) in records.items():
        folder = root / name
        hashes = reg.get("payload") or {s["path"]: s["sha256"] for s in reg["files"]}
        plan = read(folder / "frozen.json")
        require(digest(folder / "frozen.json") == hashes["plan.json"] and plan["flags"] == FLAGS,
                "different order plan")
        files = ({"solve.cpp": plan["solver_sha256"], "prepare.py": plan["preparer_sha256"]}
                 if name == "predecessor" else plan["source_sha256"])
        require(all(digest(folder / f) == h for f, h in files.items()), "different fixture sources")
        require(cloud["primary"]["boot_sha256"] != cloud["repeat"]["boot_sha256"], "same boot")
        first, second = [native(folder, phase, cloud[phase], reg, plan) for phase in BOOTS]
        for pattern, names in plan["protocol"]["groups"].items():
            for key in names:
                case = plan["cases"][key]
                require(case["stdin"] == "inputs/" + pattern and hashes[case["stdin"]] == case["stdin_sha256"]
                        and hashes["bin/" + key] == case["elf_sha256"], "case not in payload")
                rows.append(dict(case=name + "/" + key, problem=name, pattern=pattern,
                                 solver=key.removeprefix(pattern + "-"), source_sha256=files[SOURCES[name]],
                                 binary_sha256=case["elf_sha256"], input_sha256=case["stdin_sha256"],
                                 expected_sha256=case["expected_sha256"], gce_samples_ns=first[key],
                                 peer_samples_ns=second[key]))
    return rows


def ordering(rows, estimates):
    """A stable pair must have the same strictly separated order on each boot."""
    def direction(x, y):
        return (x > y) - (x < y)

    pairs = primary = repeat = stable = correct = ties = 0
    for (a, left), (b, right) in combinations(zip(rows, estimates, strict=True), 2):
        if a["problem"] != b["problem"] or a["input_sha256"] != b["input_sha256"]:
            continue
        pairs += 1
        prediction = direction(left, right)
        ties += prediction == 0
        sign = []
        separated = True
        for key in ("gce_samples_ns", "peer_samples_ns"):
            x, y = a[key], b[key]
            sign.append(direction(median(x), median(y)))
            separated &= max(x) < min(y) or max(y) < min(x)
        primary += prediction != 0 and sign[0] == prediction
        repeat += prediction != 0 and sign[1] == prediction
        if separated and sign[0] == sign[1]:
            stable += 1
            correct += sign[0] == prediction
    return dict(pairs=pairs, primary_correct=primary, repeat_correct=repeat,
                stable=stable, stable_correct=correct, predicted_ties=ties)


def identity():
    return dict(engine=revision.engine(), registrations=REGISTRATIONS, model_sha256=model.FROZEN_SHA256,
                clock=True, aslr_disabled=True, client_options=benchmark.CLIENT)


def capture(args, rows):
    root = args.capacity
    # Execute only the pinned repository input generators. Their registered
    # prepare commands also execute solvers, which would add unrelated runs.
    require(digest(root / "aonohako_shortest_paths/prepare.py") == PREPARER, "different input helper")
    opts = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    os.sched_setaffinity(0, {args.cpu})
    clients = {"v14": args.v14, "v15": args.client}
    independent.verify_installation(args, clients, revision.engine())
    measurements = []
    benchmark.overhead.MAX_CAPTURE = 8 << 20
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "Main"
        for name, source in SOURCES.items():
            folder = root / name
            gen = runpy.run_path(str(folder / ("prepare.py" if name == "predecessor" else "inputs.py")))
            plan = read(folder / "frozen.json")
            cases = [r for r in rows if r["problem"] == name]
            inputs = {}
            for pattern in plan["protocol"]["groups"]:
                params = [plan["protocol"], pattern] if name == "predecessor" else [pattern]
                values = gen["workload"](*params)
                inputs[pattern] = gen["encode"](*values)
            binaries = {}
            for row in cases:
                solver = row["solver"]
                if solver not in binaries:
                    subprocess.run(["g++", *opts, *FLAGS, "-DSOLVER_" + solver.upper(), folder / source,
                                    "-o", target], check=True)
                    binaries[solver] = target.read_bytes()
                data = inputs[row["pattern"]]
                require(benchmark.sha(binaries[solver]) == row["binary_sha256"]
                        and benchmark.sha(data) == row["input_sha256"], "different solver or input")
                target.write_bytes(binaries[solver])
                case = benchmark.Case(target, data, row["expected_sha256"])
                run = benchmark.measure(row["case"], case, "v15", args.drrun, clients, True)
                measurements.append(revision.compact(row, run))
    independent.verify_installation(args, clients, revision.engine())
    host = benchmark.overhead.host_identity(args.cpu)
    return dict(meta=identity(), host=host["cpu"]["model name"], cpu=args.cpu,
                reference=rows, measured=measurements)


def validate(data):
    require(model.exact_object(data["meta"], identity()) and uint(data["cpu"], "cpu") >= 0
            and isinstance(data["host"], str) and data["host"], "different order measurement")
    require(model.fingerprint(data["reference"]) == REFERENCE, "different order reference")
    return revision.attach(data["reference"], data["measured"])


def score(data, prices=None):
    measured = validate(data)
    if prices is None:
        prices = validation.candidates()
    result = {}
    for label, subset in (("new", NEW), ("related", set(SOURCES) - NEW)):
        rows = [r for r in measured if r["problem"] in subset]
        other = [dict(r, gce_samples_ns=r["peer_samples_ns"]) for r in rows]
        result[label] = {method: dict(primary=peer.compare(rows, ns), repeat=peer.compare(other, ns),
                                      order=ordering(rows, ns))
                         for method, ns in validation.times(rows, prices).items()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--capacity", type=Path, default=model.HERE.parent / "capacity_misses")
    parser.add_argument("--libdir", type=Path, help="directory with registered static libraries")
    parser.add_argument("--cpu", type=int)
    for flag in ("--client", "--v14", "--drrun"):
        parser.add_argument(flag, type=Path)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--capture", action="store_true")
    op.add_argument("--verify-references", action="store_true")
    args = parser.parse_args()
    if args.capture or args.verify_references:
        rows = references(args.capacity)
        require(model.fingerprint(rows) == REFERENCE, "changed native times or registrations")
        if args.verify_references:
            print(REFERENCE)
            return
        if None in (args.cpu, args.client, args.drrun, args.v14):
            parser.error("capture requires --cpu, --client, --v14 and --drrun")
        data = capture(args, rows)
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
