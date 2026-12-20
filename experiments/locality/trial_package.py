"""Compare the installed PR 342 v15 client and two bare clients with new same-server votes."""
import argparse
import json
from pathlib import Path

from . import (default_model as model, device_limits, revision, trial_installed as installed,
               trial_limits as limits, trial_projection as projection, trial_run, trial_startup as startup,
               trial_submissions, trial_worker as worker, worker_clock, worker_replay)
from collect import require

# This binary is a separate registration. Earlier campaigns still require their original server.
SERVER = "777ea1791016f0b04d6587e9e3cf114f2353fa9ad677b3cd2f4d8b64969d48be"
BATCH = limits.UNSEEN
FROZEN_CLOCKS = startup.Clock(trial_run.WORKER_RATE, trial_run.WORKER_STARTUP_NS), worker_clock.WORKER
PINS = {
    "native": {
        0: "b267f96904286ebd92629a91d58d0fac7d3987bab112ab2d8a059cc4355f78ac",
        2: "eb400dee7bc4f06bb240c5ea84a9df6278b462976cdc17d2316fae42276f5936",
    },
    "metered": {
        0: "51d467a2b4a59cdd9c00a87a7a7fdc91096c7795c7e1024c466fbb0191d45ecc",
        2: "20e6222002df9ea3c0b76be864d0e513614c22e510d312d5560a1b8ce6d94963",
    },
}


def schedule(kind, cpu):
    require(kind in PINS and type(cpu) is int and cpu in worker.CPUS, "unknown package schedule")
    specs = limits.registered(BATCH)
    return specs if kind == "native" else installed.alternating(cpu, specs)


def checked(data, kind, cpu, seen):
    specs = schedule(kind, cpu)
    return validate_capture(data, specs, cpu, seen, server=SERVER, client=model.NEW_CLIENT, native=kind == "native")


def validate_capture(data, specs, cpu, seen, *, server, client, native):
    """Verify the server, native deadline grid or ordinary packets, and all independent responses."""
    # Only the server binary changes. The pinned native archive determines the
    # kernel, machine, ASLR setting, CPU and runtime image before reading results.
    expected = dict(limits.read(cpu, BATCH)["meta"], sha256=dict(server=server))
    require(set(data) == {"meta", "rows"} and model.exact_object(data["meta"], expected),
            "different package server, CPU or runtime")
    if native:
        counts, hashes = device_limits.checked_schedule(data, specs, seen, deadlines=BATCH.deadlines)
        require(hashes == [digest for spec in specs for digest in spec["fixed"]], "different fixed requests")
        return counts
    require([r["request_sha256"] for r in data["rows"]] == [s["packet"] for s in specs],
            "different metered requests or order")
    return worker_replay.checked_receipts(specs, data["rows"], model.read_model(), seen, client=client)


def read(kind, cpu):
    require(kind in PINS and type(cpu) is int and cpu in PINS[kind], "unregistered package archive")
    data = revision.read(model.HERE / f"package-{kind}-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[kind][cpu], "different package archive")
    return data


def measurements():
    """Validate all four archives before exporting any reports or comparing estimates."""
    seen, native, reports, measured = set(), [], [], {}
    for cpu in worker.CPUS:
        votes = read("native", cpu)
        checked(votes, "native", cpu, seen)
        native.append(votes)
        data = read("metered", cpu)
        measured[cpu] = checked(data, "metered", cpu, seen)
        reports.extend(row["result"]["work_measurement"] for row in data["rows"])
    return native, measured, reports


def native_group(native, panels, *, batch=BATCH):
    """Use already verified server votes and times for these direct clients."""
    require(panels.keys() == batch.studies.keys(), "different package panel")
    specs = limits.registered(batch)
    cells = limits.collect_votes(native)
    finishes = worker.finish_times(native, specs, max(batch.deadlines))
    return dict(specs=specs, cells=cells, finishes=finishes, panels=panels,
                observed=worker.observations(panels, finishes), deadlines=batch.deadlines)


def direct_group(native, frozen, *, batch=BATCH):
    """Compare the two bare clients against the new server's native responses."""
    # Score both direct clients with the new worker targets, without using the
    # earlier worker's votes or times and without fitting to the new targets.
    runs = projection.originals(batch)
    panels = {name: study.score([r[name] for r in runs]) for name, study in batch.studies.items()}
    group = native_group(native, panels, batch=batch)
    group["samples"] = projection.samples(group, runs, "plus", frozen)
    return group


def viewer_groups():
    """Use the registered input contrasts with installed counters and same-server native votes."""
    frozen = model.read_model()
    native, measured, _ = measurements()
    sources = projection.history(frozen)
    groups, _ = projection.historical_receipts(sources, frozen)
    sources["unseen"] = direct_group(native, frozen, batch=BATCH)
    startup.disjoint(sources.values())
    fresh, _ = projection.installed_groups(dict(unseen=sources["unseen"]), measured, frozen)
    groups.update(fresh)
    return with_contrasts(groups, sources)


def with_contrasts(groups, sources):
    """Attach only the registered input pairs. Keep all timings from the selected worker."""
    require(groups.keys() == sources.keys(), "different installed groups")
    for key, group in groups.items():
        for name, panel in group["panels"].items():
            source = sources[key]["panels"][name]["arms"]["plus"]
            for axis in limits.replay.AXES[name]:
                panel["arms"]["installed"][axis] = dict(pairs=source[axis]["pairs"])
    return groups


def deadline_overlap(group, clock):
    """Keep Dispatch predictions fixed while changing which native votes supply targets."""
    specs = group["specs"]
    original = limits.vote_cells([limits.read(cpu, BATCH) for cpu in worker.CPUS], specs,
                                 deadlines=BATCH.deadlines)
    return compare_targets(specs, projection.project(group, "plus", clock),
                           dict(original=original, package=group["cells"]))


def compare_targets(specs, panels, references):
    """Measure the same first predictions on shared and exclusive settled decisions."""
    first_cells, second_cells = references.values()
    require(first_cells.keys() == second_cells.keys(), "different package deadline grid")
    targets = {}
    for name, cells in references.items():
        targets[name] = {key: status for key, cell in cells.items()
                         if (status := trial_submissions.reference([cell])) is not None}
    first, second = targets.values()
    shared = first.keys() & second.keys()
    result = dict(shared=len(shared), changed=sum(first[k] != second[k] for k in shared),
                  both_mixed=len(first_cells.keys() - first.keys() - second.keys()))

    for name, labels in targets.items():
        by_cpu = {}
        for i, cpu in enumerate(worker.CPUS):
            pairs = dict(shared=[], exclusive=[])
            for key, target in labels.items():
                index, ms = key
                spec = specs[index]
                timings = panels[spec["problem"]]["arms"]["projected"]["timings"]
                ns = timings[spec["label"]][i]["estimates"][0]
                predicted = limits.votes.TLE if ns > ms * 1_000_000 else limits.votes.AC
                pairs["shared" if key in shared else "exclusive"].append((target, predicted))
            by_cpu[f"cpu{cpu}"] = {k: limits.votes.tally(v) for k, v in pairs.items()}
        result[name] = by_cpu
    return result


def score(native, measured):
    """Use first reports for prediction and the remaining reports for stability and cost."""
    frozen = model.read_model()
    group = direct_group(native, frozen)
    clocks = FROZEN_CLOCKS
    control, dispatch = projection.unseen_results(group, clocks, frozen)

    groups, cost = projection.installed_groups(dict(unseen=group), measured, frozen)
    packaged = projection.evaluate([(groups["unseen"], clocks)], "installed")
    return dict(authority="diagnostic_only", server=SERVER, client=cost["client"],
                native_launches=len(group["cells"]) * 6, metered_launches=cost["receipts"],
                metered_cpu_ns=cost["metered_cpu_ns"], acquisition=cost["acquisition"],
                installed=packaged, control=control, dispatch=dispatch,
                dispatch_deadline_overlap=deadline_overlap(group, clocks[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", type=Path, help="make both metered request streams")
    action.add_argument("--check", type=Path)
    action.add_argument("--pack", type=Path)
    action.add_argument("--reports", action="store_true", help="export validated v15 work_measurement objects")
    parser.add_argument("--kind", choices=PINS)
    parser.add_argument("--cpu", type=int, choices=worker.CPUS)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.check or args.pack:
        if args.kind is None or args.cpu is None:
            parser.error("use --kind and --cpu with --check or --pack")
        if args.pack:
            if not args.requests or not args.archive or args.archive.exists():
                parser.error("--pack requires --requests and a new --archive")
        elif args.requests or args.archive:
            parser.error("use --requests and --archive with --pack only")
        limits.check(args.check or args.requests, schedule(args.kind, args.cpu))
        if args.pack:
            with args.pack.open("rb") as stream:
                meta, *rows = map(model.decode_report, stream)
            data = dict(meta=meta, rows=rows)
            checked(data, args.kind, args.cpu, set())
            revision.write(args.archive, data)
            print(json.dumps(dict(sha256=model.fingerprint(data), rows=len(rows))))
        return
    if args.kind is not None or args.cpu is not None or args.requests or args.archive:
        parser.error("unexpected capture arguments")
    if args.prepare:
        installed.prepare_batches(args.prepare, (BATCH,), limits.registered(BATCH))
        return
    native, measured, reports = measurements()
    if args.reports:
        for report in reports:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(native, measured), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
