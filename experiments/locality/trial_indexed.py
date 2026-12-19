"""Compare Writeback and Indexed against the same Aonohako worker votes."""
import argparse
from collections import Counter
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (default_model as model, page_marks, phase_summary, revision, trial_limits as limits,
               trial_meter, trial_rate, trial_run, trial_startup, trial_worker as worker, walk_measure as trial)
from collect import require


BATCHES = (limits.DENSITY, limits.ACCESS, limits.TRANSFERS, limits.ARRAYS)
CLIENTS = dict(base=trial_meter.WRITEBACK, plus=trial_meter.INDEXED)
PINS = {
    0: "d003bdad9abff11357c3b41ca96aa5319b7c5855660b5f1645a70ec31f44d11c",
    2: "73847c421ddc2424241f3261c40ee8d26aa9a406eea690568878ac9399b6d16f",
}


def studies(*, clients=CLIENTS):
    for batch in BATCHES:
        for name, study in batch.studies.items():
            require(study.isolated_timer, "incompatible reference timer")
            yield name, replace(study, clients=clients)


def capture(cpu, driver, libraries, out, *, clients=CLIENTS, panels=None, directory=None):
    require(not out.exists() and cpu in os.sched_getaffinity(0), "need a new archive and available CPU")
    data = {}
    prior = os.sched_getaffinity(0)
    with TemporaryDirectory() as tmp, trial.timer_owner():
        try:
            os.sched_setaffinity(0, {cpu})
            root = Path(tmp) if directory is None else directory
            root.mkdir(exist_ok=True)
            for name, study in studies(clients=clients) if panels is None else panels:
                require(name not in data and study.clients == clients, "repeated panel or different clients")
                path = root / (name + ".json.gz")
                if not path.exists():
                    study.capture(cpu, driver, libraries, path)
                # A long run can resume only from a complete checked panel.
                data[name] = revision.read(path)
                study.checked(data[name], cpu, study.plan(), model.read_model())
        finally:
            os.sched_setaffinity(0, prior)
    revision.write(out, data)
    print(model.fingerprint(data))


def read(cpu):
    data = revision.read(model.HERE / f"indexed-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[cpu] and data.keys() == dict(studies()).keys(),
            "different Indexed measurements")
    return data


def measured(*, clients=CLIENTS, reader=read, panels=None):
    runs = [reader(cpu) for cpu in trial.CPUS]
    hosts = {(run["meta"]["machine"], run["meta"]["kernel"]) for cpu in runs for run in cpu.values()}
    require(len(hosts) == 1, "different direct hosts")
    sources = studies(clients=clients) if panels is None else panels
    return {name: study.score([cpu[name] for cpu in runs]) for name, study in sources}


def votes(batch, panels, *, receipts=None):
    specs = limits.registered(batch)
    raw = [limits.read(cpu, batch) for cpu in trial.CPUS] if receipts is None else receipts
    cells = limits.vote_cells(raw, specs, deadlines=batch.deadlines)
    values = worker.finish_times(raw, specs, max(batch.deadlines))
    clocks = worker.observations(panels, values)
    decisions = {}
    for arm in CLIENTS:
        scaled = trial_rate.rescaled(panels, trial_run.WORKER_RATE, trial_run.WORKER_STARTUP_NS, arm=arm)
        for name, source, key in ((arm, panels, arm), (arm + "_projected", scaled, "scaled")):
            summary = limits.predictions(specs, cells, source, key, deadlines=batch.deadlines)
            for cpu, direction in zip(trial.CPUS, ("forward", "reverse"), strict=True):
                decisions[f"{name}_cpu{cpu}"] = trial_rate.counts(summary, direction)
                if name == "base":
                    decisions[f"worker_cpu{cpu}"] = trial_rate.counts(summary, f"cpu{cpu}")
    # The worker compares integer limits. Keep exact fractions for error factors.
    for pair in clocks.values():
        for row in pair:
            for arm in CLIENTS:
                row[arm + "_projected"] = row[arm] * trial_run.WORKER_RATE + trial_run.WORKER_STARTUP_NS
    pairs = []
    for a, b in zip(specs[::2], specs[1::2], strict=True):
        left, right = ((s["problem"], s["label"]) for s in (a, b))
        if left in clocks and right in clocks:
            pairs.append((clocks[left], clocks[right]))
    return dict(cases=len(specs), clocks=clocks, pairs=pairs, decisions=decisions)


def combine(groups):
    rows = [pair for g in groups for pair in g["clocks"].values()]
    pairs = [pair for g in groups for pair in g["pairs"]]
    totals = {}
    for group in groups:
        for name, counts in group["decisions"].items():
            totals.setdefault(name, Counter()).update(counts)
    raw = ("worker", "base", "plus")
    clocks = (*raw, "base_projected", "plus_projected")
    methods = worker.comparisons(pairs, raw)
    return dict(cases=sum(g["cases"] for g in groups), completed=len(rows), decisions=totals,
                absolute=worker.absolute(rows, clocks), agreed_125=methods["agreed_125"],
                method_ratios={k: trial_startup.ratios(pairs, k) for k in clocks})


def score(*, clients=CLIENTS, reader=read, control_study=page_marks.STUDY):
    require(control_study.clients == clients, "different clients in assembly control")
    panels = measured(clients=clients, reader=reader)
    groups = {b.prefix: votes(b, {key: panels[key] for key in b.studies}) for b in BATCHES}
    control = control_study.registered_score()
    return dict(authority="diagnostic_only", clients=clients, total=combine(groups.values()),
                batches={k: combine([g]) for k, g in groups.items()},
                readings={f"{p}/{label}": [{k: r[k] for k in ("cpu", "target_x2", "base", "plus")}
                                          for r in pair]
                          for g in groups.values() for (p, label), pair in g["clocks"].items()},
                launches=sum(panel["launches"] for panel in panels.values()),
                cost=phase_summary.acquisition_cost(panels), stability=phase_summary.agreement(panels),
                control=control)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--cpu", type=int, choices=trial.CPUS)
    for name in (*CLIENTS, "drrun"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.cpu is None or not all((args.base, args.plus, args.drrun)):
            parser.error("capture needs a CPU, both clients and drrun")
        capture(args.cpu, args.drrun.resolve(), {k: getattr(args, k).resolve() for k in CLIENTS}, args.capture)
    elif args.cpu is not None or any((args.base, args.plus, args.drrun)):
        parser.error("measurement options require --capture")
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
