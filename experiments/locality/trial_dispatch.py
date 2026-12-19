"""Check the same Short and Dispatch clients across the complete worker panel."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from . import (default_model as model, dispatches, phase_summary, revision, trial_indexed,
               trial_limits as limits, trial_meter, walk_measure as trial)
from collect import require


CLIENTS = dict(base=trial_meter.SHORT, plus=trial_meter.DISPATCH)
BATCHES = {**phase_summary.HISTORY, "density": limits.DENSITY}
PINS = {
    0: "53e3aa526b36630d417e3234d63afcdf0cd80914ef8a4f0877975f7c45f83020",
    2: "4c183b20b8b028422aa21673d8c5c759831cf60e26ea7b6dfeec18a0a378ef08",
}


def studies(*, batches=BATCHES, clients=CLIENTS):
    """Retain all eight native rounds, including the earliest pre-timer studies."""
    seen = set()
    for batch in batches.values():
        for name, study in batch.studies.items():
            require(name not in seen, "duplicate dispatch panel")
            seen.add(name)
            yield name, replace(study, clients=clients, isolated_timer=True, timer_seconds=60)


def read(cpu):
    require(type(cpu) is int and cpu in PINS, "unregistered Dispatch CPU")
    data = revision.read(model.HERE / f"dispatch-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[cpu] and data.keys() == dict(studies()).keys(),
            "different Dispatch measurements")
    return data


def measured():
    return trial_indexed.measured(clients=CLIENTS, reader=read, panels=studies())


def score():
    panels = measured()
    groups = {name: trial_indexed.votes(batch, {k: panels[k] for k in batch.studies})
              for name, batch in BATCHES.items()}
    all_cases = trial_indexed.combine(groups.values())
    problem = "opcodes"
    dispatch = next(group for name, group in groups.items() if problem in BATCHES[name].studies)
    readings = {label: [{k: row[k] for k in ("cpu", "target_x2", "base", "plus")} for row in pair]
                for (name, label), pair in dispatch["clocks"].items() if name == problem}
    require(dispatches.STUDY.clients == CLIENTS, "different dispatch control")
    control = dispatches.STUDY.registered_score()
    return dict(authority="diagnostic_only", clients=CLIENTS, total=all_cases,
                batches={name: trial_indexed.combine([g]) for name, g in groups.items()},
                launches=sum(panel["launches"] for panel in panels.values()), opcodes=readings,
                cost=phase_summary.acquisition_cost(panels), stability=phase_summary.agreement(panels),
                control=control)


def command_line(description, clients, panels, summary):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--directory", type=Path, help="keep or resume checked panels for this CPU")
    parser.add_argument("--cpu", type=int, choices=trial.CPUS)
    for name in ("drrun", *clients):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.cpu is None or not all((args.base, args.plus, args.drrun)):
            parser.error("capture needs a CPU, both clients and drrun")
        libraries = {k: getattr(args, k).resolve() for k in clients}
        trial_indexed.capture(args.cpu, args.drrun.resolve(), libraries, args.capture,
                              clients=clients, panels=panels(), directory=args.directory)
    elif any(v is not None for v in vars(args).values()):
        parser.error("measurement options require --capture")
    else:
        print(json.dumps(summary(), indent=2, allow_nan=False))


def main():
    command_line(__doc__, CLIENTS, studies, score)


if __name__ == "__main__":
    main()
