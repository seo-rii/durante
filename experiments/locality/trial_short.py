"""Compare Indexed and Short on the registered worker cases and page controls."""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (default_model as model, page_marks, revision, trial_indexed, trial_limits as limits,
               trial_meter, walk_measure as trial)
from collect import require


CLIENTS = dict(base=trial_meter.INDEXED, plus=trial_meter.SHORT)
PINS = {
    0: "568b3682c304f14107d8e91e68c55139e38fd8e7246c044f89c324a33c0f0de8",
    2: "7a0630a86217de0158e3a5eb1041e3d060de2f7cc14d8c93db5fd96055fc3643",
}
MARKS_PIN = "7ac154fda71cd4c72ab43062cb8c95d96d5e518ce3c7c74ee20eecb5dd7c48cc"
MARKS = replace(page_marks.STUDY, clients=CLIENTS, archive=model.HERE / "short-marks.json.gz", digest=MARKS_PIN)
VOTE_PINS = {
    0: "f862417dceeabd0203300c3d0d05acaa1e19db82ff7f24d965808453a6ec716c",
    2: "48318c443ff35ebd2d80380e663d9e36364c0ad36d41d1fa3c550dc163e3c2b7",
}


def read(cpu):
    data = revision.read(model.HERE / f"short-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[cpu]
            and data.keys() == dict(trial_indexed.studies(clients=CLIENTS)).keys(),
            "different Short measurements")
    return data


def repeat_density():
    """Use the same estimates twice. Only the worker measurements change."""
    batch = limits.DENSITY
    specs = limits.registered(batch)
    old = [limits.read(cpu, batch) for cpu in trial.CPUS]
    new = [revision.read(model.HERE / f"short-votes-cpu{cpu}.json.gz") for cpu in trial.CPUS]
    for cpu, run in zip(trial.CPUS, new, strict=True):
        require(model.fingerprint(run) == VOTE_PINS[cpu], "different repeated worker measurements")

    def agreed(runs):
        cells = limits.vote_cells(runs, specs, deadlines=batch.deadlines)
        return {key: cell["cpu0"][1] for key, cell in cells.items()
                if len(set(cell["cpu0"][1:] + cell["cpu2"][1:])) == 1}

    before, after = agreed(old), agreed(new)
    shared = before.keys() & after.keys()
    changed = [dict(case=specs[i]["case"], limit_ms=ms, before=before[i, ms], after=after[i, ms])
               for i, ms in sorted(shared) if before[i, ms] != after[i, ms]]
    runs = [read(cpu) for cpu in trial.CPUS]
    panels = {key: replace(panel, clients=CLIENTS).score([r[key] for r in runs])
              for key, panel in batch.studies.items()}
    result = trial_indexed.votes(batch, panels, receipts=new)
    times = {f"{problem}/{label}": [r["target_x2"] / 2 for r in pair]
             for (problem, label), pair in result["clocks"].items()}
    return dict(shared=len(shared), changed=changed, worker_ns=times, **trial_indexed.combine([result]))


def score():
    report = trial_indexed.score(clients=CLIENTS, reader=read, control_study=MARKS)
    report["repeat_density"] = repeat_density()
    return report


def capture_marks(driver, libraries, out):
    prior = os.sched_getaffinity(0)
    require(not out.exists() and prior.issuperset(trial.CPUS), "need a new archive and both CPUs")
    runs = []
    with TemporaryDirectory() as tmp, trial.timer_owner():
        try:
            for cpu in trial.CPUS:
                os.sched_setaffinity(0, {cpu})
                path = Path(tmp) / str(cpu)
                MARKS.capture(cpu, driver, libraries, path)
                runs.append(revision.read(path))
        finally:
            os.sched_setaffinity(0, prior)
    MARKS.score(runs)
    revision.write(out, runs)
    print(model.fingerprint(runs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--cpu", type=int, choices=trial.CPUS)
    target.add_argument("--marks", action="store_true", help="use the assembly controls on both CPUs")
    for name in (*CLIENTS, "drrun"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.capture:
        if (args.cpu is None and not args.marks) or not all((args.base, args.plus, args.drrun)):
            parser.error("capture needs --cpu or --marks, both clients and drrun")
        libraries = {k: getattr(args, k).resolve() for k in CLIENTS}
        if args.marks:
            capture_marks(args.drrun.resolve(), libraries, args.capture)
        else:
            trial_indexed.capture(args.cpu, args.drrun.resolve(), libraries, args.capture, clients=CLIENTS)
    elif args.cpu is not None or any((args.base, args.plus, args.drrun)):
        parser.error("measurement options require --capture")
    else:
        print(json.dumps(MARKS.registered_score() if args.marks else score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
