"""Compare 40 inputs to six native executables on two CPUs and one virtual clock."""
import argparse
import ast
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile
import tempfile

from . import (benchmark, default_model as model, device_historical, device_peers, revision, sapphire,
               walk_measure as trial)
from .archive_panel import git, verified
from collect import require, uint

ARCHIVE = model.HERE / "traffic-long-cpu1.json.gz"
PIN = "a1d426d6f5d8938c21524e635511e0a66f4355fb8a61827ca9bb353057395127"
ARMS = ("base", "plus")
CAPTURES = {
    "traffic": (trial.TRAFFIC, ARCHIVE, PIN),
    "footprint": (trial.FOOTPRINT, model.HERE / "footprint-long-cpu1.json.gz", "62c442efa88f59a213d0c879adbaf9ea84672beb1f48fad493f5382754bb0bd0"),
    "writeback": (trial.WRITEBACK, model.HERE / "writeback-long-cpu1.json.gz", "e2eb7d794c4926645f3a657b17705377e0cade82daf3073db0af46bcec05924a"),
    "branches": (trial.BRANCHES, model.HERE / "branches-long-cpu1.json.gz", "d6fbaeb3fabde5e980a0eb3b34b930d0f36fa13578a722b3e90fe79bf817b44d"),
    "address": (trial.ADDRESS, model.HERE / "address-long-cpu1.json.gz", "323229cea15c72f9c53c2560dd7a15cd5750db8ebc59a0434102ecb4cabf7c08"),
    "layout": (trial.LAYOUT, model.HERE / "layout-long-cpu1.json.gz", "dd0fcb3b5fc28a7f9d382108a0d01e66d097dd8e9ee7abe9444b4d72f895dbe3"),
    "traversal": (trial.TRAVERSAL, model.HERE / "traversal-long-cpu1.json.gz", "2606cc9ac230a24f13b3ed83f715c7a317109d8c28d173c273ce1594644d0d8a"),
    "recurrence": (trial.RECURRENCE, model.HERE / "recurrence-long-cpu1.json.gz", "dda75e1f715b27fed6d442467178d7e2b1e4cfbfedb6b8035e414fed39341e3b"),
    "resident": (trial.RESIDENT, model.HERE / "resident-long-cpu1.json.gz", "fd902e026c9d36d9423f685d92ae3c5147c1835f210c23c7f253e234652d57d6"),
    "cursors": (trial.CURSORS, model.HERE / "cursors-long-cpu1.json.gz", "1604397dc071c4e31fee825219a0d590af2cee6b3de5dac9fdac7fd7df78f1f4"),
    "depth": (trial.DEPTH, model.HERE / "depth-long-cpu1.json.gz", "456d9ad7b792e190ea1b77e68e7074a04a8c3dc9b20c253be2643403ae451165"),
    "overlap": (trial.OVERLAP, model.HERE / "overlap-long-cpu1.json.gz", "9c3c7cd261bd700549282720aa012de4c4b7a39c07d7bdd410139649fb19d650"),
}
CAPTURE = 2 << 20
CPU = 1
GENERATOR = "e2ac7af9ace09ed693d98161fd81e8ae98dadd4b"
CORPUS = "fd4e196c12e0234c2f3034ad1660d9b1f0f33da8a719ba893b7aee30ef3d427a"
MIXED = "1fcccff494c99e4346fa6c95c21396b47b3f63cd257692d13f889924fd87bb19"


def header(candidate="traffic"):
    require(candidate in CAPTURES, "unknown long comparison")
    frozen = model.read_model()
    return dict(cpu=CPU, clients=dict(base=trial.CONTROL, plus=CAPTURES[candidate][0]),
                driver=frozen["engine"]["drrun"], model=model.FROZEN_SHA256,
                registration=sapphire.REFERENCE, max_capture=CAPTURE)


def schedule(n):
    """Reverse the case order and swap which client runs first on each input."""
    for step in range(2):
        for i in range(n)[::1 - 2 * step]:
            for arm in ARMS[::1 - 2 * ((i + step) % 2)]:
                yield step, i, arm


def workloads(specs):
    """Run only the pinned native generators, skipping the mixed study's managed imports."""
    repo = model.HERE.parents[1]
    root = "experiments/contest_long_native/"
    path = root + "corpus.py"
    native = {"__name__": "native_oracles", "__file__": path}
    exec(compile(verified(git(repo, path, GENERATOR), CORPUS), path, "exec"), native)
    tree = ast.parse(verified(git(repo, root + "mixed.py", GENERATOR), MIXED))
    params = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
              if isinstance(node, ast.Assign) and node.targets[0].id in ("SEED_NAMESPACE", "SIZES")}
    sources = {}
    for spec in specs:
        problem, name = spec["problem"], spec["case"]
        if problem not in sources:
            sources[problem] = benchmark.sha(git(repo, native["SOURCES"][problem], GENERATOR))
        variant = int(name.rsplit("-", 1)[1])
        require(name == f"native-{problem}-{variant}" and variant > 0
                and sources[problem] == spec["source_sha256"], "different native source or case")
        rng = native["Random"](params["SEED_NAMESPACE"] + "/" + name)
        raw, answer = native[problem](rng, *params["SIZES"][problem][variant - 1])
        verified(answer, spec["expected_sha256"])
        require(len(answer) <= CAPTURE, "output exceeds capture limit")
        yield spec, verified(raw, spec["input_sha256"])


def prepare(destination, aonohako):
    """Recover the exact six executables and 40 inputs without launching a solver."""
    require(not destination.exists(), "use a new directory")
    specs = sapphire.validate(revision.read(sapphire.ARCHIVE))
    blob = verified(git(aonohako, sapphire.MILAN + "artifacts.tar.gz", sapphire.AONOHAKO), sapphire.ARTIFACTS)
    with (tempfile.TemporaryDirectory(dir=destination.parent) as tmp,
          tarfile.open(fileobj=BytesIO(blob), mode="r:gz") as archive):
        source = Path(tmp) / "inputs"
        source.mkdir(mode=0o700)
        for spec, raw in workloads(specs):
            binary = source / spec["binary_sha256"]
            if not binary.exists():
                data = archive.extractfile(spec["source_sha256"] + "/Main").read()
                binary.write_bytes(verified(data, spec["binary_sha256"]))
                binary.chmod(0o500)
            (source / spec["input_sha256"]).write_bytes(raw)
        binaries = checked_cases(source, specs)
        source.rename(destination)
    return dict(inputs=len(specs), executables=len(binaries), registration=sapphire.REFERENCE)


def checked_cases(source, specs):
    """Verify all artifacts and inputs before the first launch."""
    binaries = {}
    for spec in specs:
        binary = spec["binary_sha256"]
        if binary not in binaries:
            path = source / binary
            require(path.is_file() and os.access(path, os.X_OK)
                    and benchmark.sha(path.read_bytes()) == binary, "different executable")
            binaries[binary] = path
        require(benchmark.sha((source / spec["input_sha256"]).read_bytes()) == spec["input_sha256"],
                "different standard input")
    return binaries


def capture(source, drrun, clients, candidate="traffic"):
    meta = header(candidate)
    require(os.sched_getaffinity(0) == {CPU}, "pin the registered CPU")
    require(benchmark.sha(drrun.read_bytes()) == meta["driver"]
            and benchmark.sha((drrun.parents[1] / "lib64/release/libdynamorio.so").read_bytes())
            == model.read_model()["engine"]["core"], "different runtime")
    require({name: benchmark.sha(p.read_bytes()) for name, p in clients.items()} == meta["clients"]
            and len({len(os.fsencode(p)) for p in clients.values()}) == 1, "different paired clients")
    specs = sapphire.validate(revision.read(sapphire.ARCHIVE))
    binaries = checked_cases(source, specs)
    frozen = model.read_model()
    rows = []
    for step, i, arm in schedule(len(specs)):
        spec = specs[i]
        raw = (source / spec["input_sha256"]).read_bytes()
        require(benchmark.sha(raw) == spec["input_sha256"], "changed input")
        case = benchmark.Case(binaries[spec["binary_sha256"]], raw, spec["expected_sha256"])
        row = benchmark.measure(spec["case"], case, "v15", drrun, {"v15": clients[arm]}, True,
                                stdout_limit=CAPTURE)
        estimate = model.estimate_ns(model.features(row), frozen)
        rows.append(dict(step=step, index=i, client=arm, reading=row, estimate_ns=estimate))
    checked_cases(source, specs)
    return dict(meta=meta, rows=rows)


def score(data, candidate="traffic"):
    require(isinstance(data, dict) and data.keys() == {"meta", "rows"}
            and model.exact_object(data["meta"], header(candidate)), "different capture")
    specs = sapphire.validate(revision.read(sapphire.ARCHIVE))
    require(isinstance(data["rows"], list) and len(data["rows"]) == 2 * len(ARMS) * len(specs),
            "incomplete schedule")
    frozen = model.read_model()
    seen = set()
    batches = [{key: [] for key in ARMS} for _ in range(2)]
    for (step, i, arm), item in zip(schedule(len(specs)), data["rows"], strict=True):
        spec = specs[i]
        require(isinstance(item, dict) and item.keys() == {"step", "index", "client", "reading", "estimate_ns"}
                and type(item["step"]) is type(item["index"]) is int
                and (item["step"], item["index"], item["client"]) == (step, i, arm), "different schedule")
        row = item["reading"]
        require(isinstance(row, dict) and row.keys() == device_historical.FIELDS
                and row["case"] == spec["case"] and row["arm"] == "v15"
                and isinstance(row["activity"], dict) and uint(row["activity"].get("version"), "activity") == 2
                and uint(row["cpu_ns"], "CPU time") > 0 and row["cpu_ns"] % 1000 == 0
                and uint(row["wall_ns"], "wall time") > 0, "different measurement")
        ns = model.estimate_ns(model.features(row), frozen)
        digest = model.fingerprint(row)
        require(digest not in seen, "reused measurement")
        seen.add(digest)
        require(uint(item["estimate_ns"], "estimate") == ns, "changed estimate")
        batches[step][arm].append(dict(spec, estimate=ns, boundary="aonohako_wait_rusage",
                                       peer=spec["sapphire_samples_ns"], cpu_ns=row["cpu_ns"]))
    results = []
    for batch in batches:
        results.append({name: dict(device_peers.panel(rows, "binary_sha256"),
                                   cpu_ns=sum(row["cpu_ns"] for row in rows)) for name, rows in batch.items()})
    return dict(authority="diagnostic_only", training="Milan", meta=data["meta"], launches=len(seen),
                passes=results)


def registered_score(candidate="traffic"):
    require(candidate in CAPTURES, "unknown long comparison")
    _, path, expected = CAPTURES[candidate]
    data = revision.read(path)
    require(model.fingerprint(data) == expected, "different long measurements")
    return score(data, candidate)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", choices=CAPTURES, default="traffic", help="registered client comparison")
    parser.add_argument("--prepare", type=Path, help="recover inputs and executables in a new directory")
    parser.add_argument("--aonohako", type=Path, help="local Aonohako repository for --prepare")
    capture_options = ("capture", "source", "drrun", "base", "plus")
    for name in capture_options:
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args(argv)
    options = [getattr(args, name) for name in capture_options]
    if args.prepare or args.aonohako:
        if not args.prepare or not args.aonohako or any(options):
            parser.error("supply --prepare and --aonohako together without capture options")
        result = prepare(args.prepare, args.aonohako)
    elif not any(options):
        result = registered_score(args.candidate)
    elif all(options) and not args.capture.exists():
        data = capture(args.source.resolve(), args.drrun.resolve(),
                       dict(base=args.base.resolve(), plus=args.plus.resolve()), args.candidate)
        result = score(data, args.candidate)
        revision.write(args.capture, data)
    else:
        parser.error("provide a new --capture with --source, --drrun, --base and --plus")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
