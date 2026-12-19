"""Cross native, engine and both plain clients on near-empty and larger calls to the same solvers."""
import argparse
from collections import defaultdict
from itertools import permutations
import json
import os
from pathlib import Path
import shutil
from statistics import median
import tempfile

from . import benchmark, default_model as model, independent, long_worker, revision
from collect import require

ARCHIVE = model.HERE / "invocation.json.gz"
ARMS = ("native", "engine", "v14", "v15")
ORDERS = list(permutations(ARMS))
# Queens(1) = 1. There are no primes <= 1.
CASES = [(language, mode, size, result)
         for mode, small, larger in ((0, 1, 2), (1, 0, 1))
         for size, result in [(1, small), *long_worker.TASKS[mode][1][:larger]]
         for language in long_worker.LANGUAGES]


def schedule():
    for trial in range(len(ORDERS)):
        for index, (language, mode, size, result) in enumerate(CASES):
            name = f"{long_worker.TASKS[mode][0]}-{size}-{language}"
            for arm in ORDERS[(trial + index) % len(ORDERS)]:
                yield name, language, mode, size, result, arm


def contract(worker):
    hashes = revision.read(worker)["meta"]["sha256"]
    for source in long_worker.LANGUAGES.values():
        require(hashes[source] == benchmark.sha((model.HERE / source).read_bytes()), "different local worker source")
    return dict(installation=revision.engine(), aslr_disabled=True, clock=False, engine=benchmark.ENGINE,
                client=benchmark.CLIENT, solvers={k: hashes[k] for k in long_worker.LANGUAGES})


def capture(args):
    os.sched_setaffinity(0, {args.cpu})
    info = benchmark.overhead.host_identity(args.cpu)
    settings = contract(args.worker)
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clients = {"v14": work / "v14.so", "v15": work / "v15.so"}
        shutil.copyfile(args.v14, clients["v14"])
        shutil.copyfile(args.client, clients["v15"])
        independent.verify_installation(args, clients, settings["installation"])
        for lang, digest in settings["solvers"].items():
            shutil.copy(args.binaries / lang, work / lang)
            require(benchmark.sha((work / lang).read_bytes()) == digest, "different local worker binary")
        for name, lang, mode, size, result, arm in schedule():
            case = benchmark.Case(work / lang, f"{mode} {size}\n".encode(), benchmark.sha(f"{result}\n".encode()))
            runs.append(benchmark.measure(name, case, arm, args.drrun, clients, False))
        independent.verify_installation(args, clients, settings["installation"])
    return dict(contract=settings, host=dict(cpu=args.cpu, model=info["cpu"]["model name"], kernel=info["kernel"]),
                runs=runs)


def score(data, worker=long_worker.ARCHIVE):
    require(model.exact_object(data["contract"], contract(worker)), "different cost control")
    host = data["host"]
    require(type(host["cpu"]) is int and host["cpu"] >= 0 and all(
        isinstance(host[k], str) and host[k] for k in ("kernel", "model")), "invalid cost host")
    timings = defaultdict(list)
    signals = {}
    base = {"case", "arm", "cpu_ns", "wall_ns"}
    exact = base.union(model.native.BASE)
    fields = {"native": base, "engine": base, "v14": exact,
              "v15": exact.union({"locality", "activity"}, model.native.REP_FIELDS)}
    for row, (name, *_, arm) in zip(data["runs"], schedule(), strict=True):
        require(row["case"] == name and row["arm"] == arm and set(row) == fields[arm], "unexpected observation")
        require(all(type(row[f]) is int and 0 < row[f] < 2**64 for f in ("cpu_ns", "wall_ns")), "invalid cost")
        timings[name, arm].append(row["cpu_ns"])
        if arm in ("v14", "v15"):
            counters = {k: row[k] for k in fields[arm] - base}
            if arm == "v15":
                model.features(row)
            require(all(type(counters[k]) is int and 0 <= counters[k] < 2**64 for k in model.native.BASE)
                    and counters["instructions"] > 0, "invalid work counters")
            require(signals.setdefault((name, arm), counters) == counters, "different work at fixed layout")
    result = {}
    for lang, mode, size, _ in CASES:
        task = long_worker.TASKS[mode][0]
        name, short = f"{task}-{size}-{lang}", f"{task}-1-{lang}"
        times = {k: median(timings[name, k]) for k in ARMS}
        net = {k: v - median(timings[short, k]) for k, v in times.items()}
        result[name] = dict(cpu_ms={k: v / 1e6 for k, v in times.items()},
                            increase_ms={k: v / 1e6 for k, v in net.items()})
    return dict(launches=len(data["runs"]), repetitions=len(ORDERS), cases=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--worker", type=Path, default=long_worker.ARCHIVE,
                        help="long-worker.json.gz from the matching build")
    parser.add_argument("--capture", action="store_true")
    for argument in ("drrun", "client", "v14", "binaries"):
        parser.add_argument("--" + argument, type=Path)
    parser.add_argument("--cpu", type=int)
    args = parser.parse_args()
    if args.capture:
        if not all((args.binaries, args.drrun, args.client, args.v14)) or args.cpu is None:
            parser.error("capture requires both clients, drrun, local worker binaries and a CPU")
        if args.archive.exists():
            parser.error("use a new destination")
        data = capture(args)
        result = score(data, args.worker)
        revision.write(args.archive, data)
    else:
        result = score(revision.read(args.archive), args.worker)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
