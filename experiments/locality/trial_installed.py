"""Replay ordinary installed v15 receipts alongside direct runs and native worker votes."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
from shutil import copyfileobj
import sys
from tempfile import TemporaryDirectory

from . import (default_model as model, revision, trial_limits as limits, trial_replay as replay,
               trial_gaps, trial_stability, trial_submissions, trial_worker as clocks, worker_replay)
from collect import require

BATCHES = (limits.SEQUENCES, limits.SUSTAINED, limits.COMPLEXITY)
GROUPS = {
    "original": BATCHES,
    "trial": (limits.TRANSFER,),
    "extension": (limits.EXTENSION,),
    "holdout": (limits.HOLDOUT,),
    "arithmetic": (limits.ARITHMETIC,),
    "access": (limits.THRESHOLDS, limits.AFFINE, limits.ACCESS),
    "transfers": (limits.TRANSFERS,),
    "arrays": (limits.ARRAYS,),
    "records": (limits.RECORDS,),
    "routes": (limits.ROUTES,),
    "queries": (limits.QUERIES,),
    "lineage": (limits.LINEAGE,),
    "strings": (limits.STRINGS,),
    "searches": (limits.SEARCHES,),
    "workloads": (limits.WORKLOADS,),
    "scans": (limits.SCANS,),
    "structures": (limits.STRUCTURES,),
    "grids": (limits.GRIDS,),
    "challenges": (limits.CHALLENGES,),
    "arrangements": (limits.ARRANGEMENTS,),
}
CPUS = clocks.CPUS
PINS = {
    0: "1a54fc4490827bb309b9e5cb5dd0267b2d726c7ab64ff596cc4341d3e502cfc1",
    2: "25d997827560c2213d878737193584a1bb2ad48b26523002ebf3d9e3f5c3f2e7",
}
GROUP_PINS = {
    "original": PINS,
    "arrangements": {
        0: "194b65657a20d27949cbc87e8f4d874e618d36cbb466c79e803b3c49e7efe64f",
        2: "b165e0ce6f272edfac8ad375c72a7e2b66fd4ef87ab304c22fa64ab4426eff12",
    },
    "challenges": {
        0: "5c6ab528af24c5c1156e275a1647ab2bd93abe0ae77392c787543e9b269605ac",
        2: "60fb899b2f348dc726e18d549b256f2f77b4ae4d4f02bc123a73b6e8b7e27ac0",
    },
    "grids": {
        0: "32e6a02e3150dfd8d4c6dcfcb82f91897dbea8476f8d0a0632560cebc36e3940",
        2: "56f35ee801fda1629b05b1df6ae217d3882ffcae8a919770c85fe6f2c538c88c",
    },
    "structures": {
        0: "a7f9cee4c0a331de3492f84489ab5136b9aa6e27399d7817b116487f82d87d71",
        2: "7e92f1d85c40093248a9731e67b4624166f3eea614b14320c86e99fa9222dcc4",
    },
    "scans": {
        0: "f23d838a5d24b4dd2eacb51a1c0d4ce0d14f226b27db27a20cf440f3d0e211f4",
        2: "a3aca5d354f350a808d627c42d7118082d87ca6304d19c4eb11aed6bb0bf4b60",
    },
    "workloads": {
        0: "f71190643c7e3f5f38f5e1112dd80544d6894a5dc0a88655cc399c24ecc850f6",
        2: "bbe86991fd43701e1bff93f0eb235681fcf7b8b493cdeb09093630e2077baf8e",
    },
    "searches": {
        0: "c8ef7c92da009a323b4e72596ed5c73e44742a71cf5fc5de5dfc4143b7879a45",
        2: "470953a7251ee3d88482ce8d7ddd0dad53e6e0f66b8662d9903fae521bbe0e58",
    },
    "strings": {
        0: "7a36cf639007bc5e755ef56a12277ce4e89e2344f6d2869ea4ce069f4ab1c1df",
        2: "2bd0de30f81687b0183cfef637d1877116cf2956d359879307bc692736b84009",
    },
    "lineage": {
        0: "16ebc4c3f934b119de4a686ef2cbc13b9ee5392a095845f2199a2afd03a8abb4",
        2: "9f3f172bd36eb91363cba2f2de25b4ccaa76bd82536a09882b4e84564576537c",
    },
    "queries": {
        0: "ad88768cb340b4dcbdcfceb300f489fc2adc91ab8c71a996cc119f5b1ca63214",
        2: "b584cdac30d704c0e5d5d047be8fd4fb8fb39e514b22db4e647c06ae77ec3cda",
    },
    "routes": {
        0: "7c1cf5edfdec4b9846ccb202b7086d0a2f96cfd25c2808e360a0e1f2abfb55f9",
        2: "12a223021b6fe3a6e618e1967f0ae9c817c36ffc314b971da4d6b58d712ee4c8",
    },
    "records": {
        0: "e8d49826c1aa0687c230eec8518022e7dedb9844a87766ce76d2846a2dc2b76e",
        2: "177fa3dbfdf83dd0a12b1ae013ead81856a923ff8177b4be6a5ed8ed10351eb9",
    },
    "arrays": {
        0: "3a28e1ca3170b8ee0172fd8132bcdac5abce84682a80c43f41a3efdc470ff806",
        2: "73d2f3396be329fe276525e7547f9a850e8fa3f8b3a30fe509b8ee8275bdab5a",
    },
    "transfers": {
        0: "27e2fc213a0c0d72141314d7a063c888f710fb85fa6fb1584030a0ed61be27ab",
        2: "08aff7e03f1838b1242ed3a7bc97b1eec083da7e56d619f751452941c5a78798",
    },
    "trial": {
        0: "f01056ccae3395d0268d55fcc7d3d7214c28dadbd5984f867abbaa3cccd7920f",
        2: "9aec32eb49244ea0270e0be4c46084cc21794dc985cb6cbafefa5ea58eb11107",
    },
    "extension": {
        0: "941b522c34c5826cd8daf577b9ed4c9c51edeebb83a9a7f848b5260295d923b4",
        2: "2c3f199fc56dfd3d3df67c14b1f0d24b96ff094a5efcc63b9e59698e6b12544b",
    },
    "holdout": {
        0: "ce61aae23c955e0a5d20162bcd92ce2768616c1af8fc504f425fdb47eba51ce6",
        2: "58f3e1f40c76791eae6af4dfdddc0d96b96ced4932615fde95da65248d783048",
    },
    "arithmetic": {
        0: "f17d737a051cd9889002c9853482a6cc46b74aca959ff3c20f79a6f8581d65bc",
        2: "6eae8ae3d193bba37a34c0fcd29d2c92289eb5b2dc11f2b7590fb6ae66b6b85e",
    },
    "access": {
        0: "6f386c709b9e8dd958bf1edded8ed703a29993ce0cb7b23fefbaf744c5c22794",
        2: "5bc3eb6b143f73ae0a64cb6ec633f012fa871e459977bd823c33e9c7003f3efd",
    },
}


def selected(group, all_groups):
    require(group in GROUPS and (not all_groups or group == "original"), "unexpected installed group")
    return tuple(GROUPS) if all_groups else (group,)


def enrolled(groups):
    specs = [r for name in groups for batch in GROUPS[name] for r in limits.registered(batch)]
    require(len({s["packet"] for s in specs}) == len(specs), "duplicate request across panels")
    require(len({s["case"] for s in specs}) == len(specs), "duplicate case across panels")
    return specs


def pairs(rows, reverse):
    it = iter(rows)
    for a, b in zip(it, it, strict=True):
        yield from ((b, a) if reverse else (a, b))


def alternating(cpu, specs):
    """The first method alternates between CPUs and again on the second pass."""
    require(type(cpu) is int and cpu in CPUS, "unexpected receipt CPU")
    return [s for step in CPUS for s in pairs(specs, cpu != step)]


def schedule(cpu, group="original"):
    return alternating(cpu, enrolled(selected(group, False)))


def prepare(directory, group="original"):
    specs = enrolled(selected(group, False))
    prepare_batches(directory, GROUPS[group], specs)


def prepare_batches(directory, batches, specs):
    directory.mkdir()
    first, second = (directory / f"cpu{cpu}.jsonl.gz" for cpu in CPUS)
    # The two CPU orders reuse the same gzip members. Swap only adjacent
    # packets in memory, then append the other CPU's first pass verbatim.
    with TemporaryDirectory(dir=directory) as tmp, first.open("xb") as plain, \
            gzip.open(second, "xb", compresslevel=1) as swapped:
        for batch in batches:
            path = Path(tmp) / batch.prefix
            rows = limits.generate(path, batch)
            require(model.fingerprint(rows) == batch.registration, "different ordinary registration")
            with path.open("rb") as source:
                copyfileobj(source, plain)
            with gzip.open(path, "rb") as source:
                swapped.writelines(pairs(source, True))
            path.unlink()
    with first.open("rb") as source, second.open("ab") as target:
        remaining = target.tell()
        copyfileobj(source, target)
    with second.open("rb") as source, first.open("ab") as target:
        while remaining:
            chunk = source.read(min(remaining, 1 << 20))
            require(chunk, "truncated reverse schedule")
            target.write(chunk)
            remaining -= len(chunk)
    for cpu in CPUS:
        limits.check(directory / f"cpu{cpu}.jsonl.gz", alternating(cpu, specs))


def validated_work(data, cpu, streams, group="original"):
    specs = schedule(cpu, group)
    worker_replay.check_header(data, count=len(specs), requests=model.fingerprint([s["packet"] for s in specs]))
    require(data["meta"]["cpu"] == cpu, "wrong receipt CPU")
    return worker_replay.checked_receipts(specs, data["rows"], model.read_model(), streams)


def checked(data, cpu, streams, group="original"):
    work = validated_work(data, cpu, streams, group)
    frozen = model.read_model()
    results = defaultdict(list)
    for row in work:
        results[row["case"]].append(dict(
            estimated_cpu_ns=model.estimate_ns(model.features(row), frozen),
            work=row["instructions"] + row["movs_bytes"] + row["stos_bytes"],
            metered_cpu_ns=row["cpu_ns"]))
    require(all(len(v) == 2 for v in results.values()), "missing receipt")
    return dict(results)


def read(cpu, group="original"):
    require(group in GROUP_PINS and type(cpu) is int and cpu in CPUS and cpu in GROUP_PINS[group],
            "unregistered installed archive")
    prefix = "installed" if group == "original" else f"installed-{group}"
    data = revision.read(model.HERE / f"{prefix}-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == GROUP_PINS[group][cpu], "different installed archive")
    return data


def timing_rows(spec, runs):
    for cpu in CPUS:
        samples = runs[cpu][spec["case"]]
        yield dict(case=spec["label"], spec=spec, work=samples[0]["work"],
                   estimates=[r["estimated_cpu_ns"] for r in samples])


def compare(batch, runs, direct):
    specs = limits.registered(batch)
    deadlines = batch.deadlines
    native = [limits.read(cpu, batch) for cpu in CPUS]
    cells = limits.vote_cells(native, specs, deadlines=deadlines)
    reference = clocks.finish_times(native, specs, max(deadlines))
    require(direct["panels"].keys() == batch.studies.keys(), "different installed comparison panels")
    panels = {name: dict(panel, arms=dict(panel["arms"])) for name, panel in direct["panels"].items()}
    observed = clocks.observations(panels, reference)
    costs, ratios = [], []
    for s in specs:
        problem, label = s["problem"], s["label"]
        arms = panels[problem]["arms"]
        timings = arms.setdefault("installed", dict(timings={}))["timings"]
        timings[label] = list(timing_rows(s, runs))
        estimates = []
        for i, cpu in enumerate(CPUS):
            estimates.extend(timings[label][i]["estimates"])
            costs.extend(row["metered_cpu_ns"] for row in runs[cpu][s["case"]])
            if (problem, label) in observed:
                row = observed[problem, label][i]
                require(row["cpu"] == cpu, "mismatched worker CPU")
                row["installed"] = timings[label][i]["estimates"][0]
        ratios.append(max(estimates) / min(estimates))
    meters = ("base", "plus", "installed")
    repeated = trial_stability.bounds(panels, reference, arms=meters)
    return dict(cases=len(specs), receipts=len(costs), metered_cpu_ns=sum(costs),
                stable_1pct=sum(r <= 1.01 for r in ratios), max_ratio=max(ratios),
                deadline_ms=max(deadlines), completed=len(observed),
                repeat_limits=trial_stability.deadlines(repeated, ("worker", *meters)),
                excluded=[s["case"] for s in specs if (s["problem"], s["label"]) not in observed],
                registered_inputs={p.STUDY.inputs.name.removesuffix("-inputs.json.gz"): len(p.SAMPLES)
                                   for p in batch.panels},
                submissions=trial_submissions.compare(specs, cells, panels, deadlines, observed),
                clocks=clocks.summarize(panels, observed, readings=(*clocks.READINGS, "installed")),
                decisions={a: limits.predictions(specs, cells, panels, a, deadlines=deadlines)
                           for a in meters})


def captures(group="original", *, all_groups=False):
    groups = selected(group, all_groups)
    if all_groups:
        enrolled(groups)  # Check disjoint registrations before emitting any reports.
    streams = set()
    for name in groups:
        for cpu in CPUS:
            data = read(cpu, name)
            yield cpu, data["rows"], checked(data, cpu, streams, name)


def reports(stream, group="original", *, all_groups=False):
    """Write the original measurement objects in acquisition order for the Go CLI."""
    for _, rows, _ in captures(group, all_groups=all_groups):
        for row in rows:
            print(json.dumps(row["result"]["work_measurement"], separators=(",", ":"), allow_nan=False),
                  file=stream)


def score(group="original", *, all_groups=False):
    batches = [batch for name in selected(group, all_groups) for batch in GROUPS[name]]
    runs = {cpu: {} for cpu in CPUS}
    for cpu, _, values in captures(group, all_groups=all_groups):
        require(runs[cpu].keys().isdisjoint(values), "reused installed case")
        runs[cpu].update(values)
    if all_groups or group != "original":
        from . import phase_replay, phase_summary

        candidate = phase_replay.WRITEBACK.candidate
        studies, registered = phase_summary.studies(phase_replay.WRITEBACK)
        direct = {b.prefix: studies[key] for key, b in registered.items() if b in batches}
    else:
        candidate = replay.trial.FEEDBACK
        direct = {b.prefix: replay.transfer_score(b.studies) for b in batches}
    require(len(direct) == len(batches) and all(study["candidate"] == candidate for study in direct.values()),
            "incomplete or mixed installed comparison")
    count = sum(len(pair) for batch in runs.values() for pair in batch.values())
    return dict(authority="diagnostic_only", installed=model.NEW_CLIENT, candidate=candidate, receipts=count,
                batches={b.prefix: compare(b, runs, direct[b.prefix]) for b in batches})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", type=Path, help="create a new directory with both worker schedules")
    action.add_argument("--check", type=Path)
    action.add_argument("--gaps", action="store_true", help="compare speed gaps and near ties across CPUs")
    action.add_argument("--submissions", action="store_true", help="compare whole executable verdicts at each limit")
    action.add_argument("--reports", action="store_true", help="emit the checked worker measurements as JSONL")
    action.add_argument("--pack", type=Path)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--group", choices=GROUPS, default="original", help="select a registered worker schedule")
    scope.add_argument("--all", action="store_true", help="export all installed reports or score the latest campaign")
    parser.add_argument("--cpu", type=int, choices=CPUS)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.all and (args.pack or args.check or args.prepare):
        parser.error("use --all for --reports or scoring only")
    if args.pack:
        if not args.archive or args.archive.exists() or not args.requests or args.cpu is None:
            parser.error("use --cpu, --requests and an unused --archive with --pack")
        limits.check(args.requests, schedule(args.cpu, args.group))
        with args.pack.open("rb") as stream:
            meta, *rows = map(model.decode_report, stream)
        data = dict(meta=meta, rows=rows)
        runs = checked(data, args.cpu, set(), args.group)
        revision.write(args.archive, data)
        print(json.dumps(dict(sha256=model.fingerprint(data), cases=len(runs), receipts=len(rows))))
    elif args.requests or args.archive or (args.check is None) != (args.cpu is None):
        parser.error("use --cpu with --check or --pack only")
    elif args.check:
        limits.check(args.check, schedule(args.cpu, args.group))
    elif args.prepare:
        prepare(args.prepare, args.group)
    elif args.reports:
        reports(sys.stdout, args.group, all_groups=args.all)
    else:
        result = score(args.group, all_groups=args.all)
        if args.submissions:
            result = trial_submissions.summarize(result)
        elif args.gaps:
            result = trial_gaps.summarize(result)
        print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
