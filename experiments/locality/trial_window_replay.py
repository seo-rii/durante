"""Retest whole submissions at integer limits missed by the original worker grid."""
import argparse
from collections import defaultdict
from dataclasses import replace
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (crossover_replay, default_model as model, long_worker as worker, phase_summary, revision,
               trial_limits as limits, trial_prospective, trial_ranking, trial_v15r1, trial_windows as windows,
               trial_worker)
from collect import require, uint

REGISTRATION = model.HERE / "window-requests.json.gz"
PLAN_SHA256 = "af21e6338a1603b997731b59317d23328c6933b25b1b2be95d751f973f345ec6"
REQUESTS_SHA256 = "9f0ce95e9d734cafdeb665ddebe28a80faee3d1fccc6749bce44d42b3bc23ff8"


def plan(rows):
    """Pick one new integer limit per flagged build, minimizing distance to the gap midpoint."""
    targets = {}
    grids = defaultdict(set)
    for program, row in sorted(rows.items()):
        if not row["additional"]:
            continue
        candidates = set(range(row["first_ms"], row["last_ms"] + 1)).difference(row["grid_ms"])
        midpoint_x2 = (max(row["peaks_ns"]) + row["native_low_ns"] if row["missed"] else
                       row["native_high_ns"] + min(row["peaks_ns"]))
        ms = min(candidates, key=lambda x: (abs(x * 2_000_000 - midpoint_x2), x))
        control = max(row["grid_ms"])
        targets[program] = dict(ms=ms, miss=row["missed"], control=control,
                                window=[row["first_ms"], row["last_ms"]])
        grids[program.split("/", 1)[0]].update((ms, control))
    return dict(targets=targets, grids={k: sorted(v) for k, v in sorted(grids.items())})


def selection():
    samples, votes = windows.load()
    selected = plan(windows.windows(samples, votes, "installed"))
    require(model.fingerprint(selected) == PLAN_SHA256, "different deadline selection")
    return selected


def panels(grids, *, sources=None):
    """Preserve the original request order within each problem, including both methods."""
    source = {}
    if sources is None:
        later = [batch for (_, name), batch in trial_v15r1.PAIRS
                 if name not in trial_prospective.BATCHES and batch.studies.keys() & grids.keys()]
        sources = (*phase_summary.HISTORY.values(), *trial_prospective.BATCHES.values(), *later)
    for batch in sources:
        ordered = limits.registered(batch)
        for panel in batch.panels:
            problem = panel.STUDY.inputs.name.removesuffix("-inputs.json.gz")
            if problem in grids:
                require(problem not in source, "duplicate window problem")
                specs = [s for s in ordered if s["problem"] == problem]
                trial_ranking.build_grid(specs)
                source[problem] = replace(batch, panels=(panel,), studies={problem: panel.STUDY}), specs
    require(source.keys() == grids.keys(), "unknown window problem")
    for problem in sorted(grids):
        yield problem, *source[problem]


def prepare(path, grids, *, sources=None):
    """Write each executable only once per problem. Check each reconstructed request before capture."""
    with gzip.open(path, "xb", compresslevel=2) as stream, TemporaryDirectory() as tmp:
        for name, batch, specs in panels(grids, sources=sources):
            original = Path(tmp) / "requests.gz"
            rebuilt = limits.generate(original, batch)
            require([r for r in rebuilt if r["packet"]] == specs, "different worker registration")
            binaries, inputs = {}, []
            with gzip.open(original, "rb") as source:
                for spec, line in zip(specs, source, strict=True):
                    body = json.loads(line)
                    key, encoded = spec["binary_sha256"], body["binaries"][0]["data_b64"]
                    require(binaries.setdefault(key, encoded) == encoded, "different window executable")
                    case = dict(language=body["lang"], stdin=body["stdin"], expected_stdout=body["expected_stdout"])
                    inputs.append([key, case])
            original.unlink()
            stream.write(worker.canonical(dict(deadlines=grids[name], binaries=binaries)) + b"\n")
            for pair in zip(inputs[::2], inputs[1::2], strict=True):
                stream.write(worker.canonical(pair) + b"\n")
            stream.write(b"\n")


def requests(path, grids, *, sources=None):
    """Verify original packets and bind all new native variants to the selected deadlines."""
    result = []
    specs = [s for _, _, selected in panels(grids, sources=sources) for s in selected]
    with gzip.open(path, "rb") as stream:
        pairs = zip(specs[::2], specs[1::2], strict=True)
        for pair, (deadlines, lines) in zip(pairs, worker.window_pairs(stream), strict=True):
            for spec, line in zip(pair, lines, strict=True):
                require(deadlines == grids[spec["problem"]]
                        and worker.digest(line[:-1]) == spec["packet"], "different window packet or limits")
                fixed = limits.fixed_digests(line[:-1], deadlines)
                result.append(dict(case=spec["case"], fixed=fixed))
    return result


def registered():
    data = revision.read(REGISTRATION)
    require(model.fingerprint(data) == REQUESTS_SHA256, "different window registration")
    selected = data["selection"]
    require(model.fingerprint(selected) == PLAN_SHA256, "different window plan")
    return selected, checked_specs(selected, data["requests"])


def checked_specs(selected, requests, *, sources=None):
    """Bind every deadline to its input, including the original uncensored control."""
    specs = []
    digests = set()
    items = (s for _, _, group in panels(selected["grids"], sources=sources) for s in group)
    for spec, item in zip(items, requests, strict=True):
        deadlines = selected["grids"][spec["problem"]]
        require(item["case"] == spec["case"] and len(deadlines) == len(item["fixed"])
                and all(map(worker.valid_digest, item["fixed"])), "different window schedule")
        fixed = dict(zip(deadlines, item["fixed"], strict=True))
        require(not digests.intersection(item["fixed"]) and len(set(item["fixed"])) == len(fixed),
                "duplicate window request")
        digests.update(item["fixed"])
        require(fixed[max(deadlines)] == spec["fixed"][-1], "changed original control")
        specs.append(dict(spec, fixed=fixed))
    return specs


def validate(data, cpu, specs, seen, *, server=trial_v15r1.SERVER):
    """Verify the mounted server and independent receipts, including the CPU source and answer digest."""
    require(type(cpu) is int and cpu in trial_worker.CPUS, "unknown window CPU")
    expected = dict(limits.read(cpu, limits.UNSEEN)["meta"], sha256=dict(server=server))
    require(set(data) == {"meta", "rows"} and model.exact_object(data["meta"], expected),
            "different window server or CPU")
    require(len(specs) > 0 and len(data["rows"]) * 2 == len(specs), "missing window pairs")
    count = 0
    for pair, group in enumerate(data["rows"]):
        require(set(group) == {"pair", "trials"} and uint(group["pair"], "pair") == pair,
                "different window pair")
        deadlines = list(specs[2 * pair]["fixed"])
        require(deadlines == list(specs[2 * pair + 1]["fixed"]), "different paired deadlines")
        schedule = list(worker.window_schedule(pair, deadlines, cpu))
        require(len(group["trials"]) == len(schedule), "missing window vote")
        for (index, ms), run in zip(schedule, group["trials"], strict=True):
            require(set(run) == {"index", "limit_ms", "elapsed_ns", "receipt"}
                    and uint(run["index"], "index") == index and uint(run["limit_ms"], "deadline") == ms,
                    "different window order")
            receipt, _, _ = crossover_replay.checked_trial(specs[index], run, "fixed", ms, seen)
            require(receipt["request_sha256"] == specs[index]["fixed"][ms], "changed window request")
            count += 1
    return count


def arguments(description, *, register):
    parser = argparse.ArgumentParser(description=description)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", type=Path)
    if register:
        action.add_argument("--register", type=Path)
    else:
        parser.set_defaults(register=None)
    action.add_argument("--check", type=Path)
    action.add_argument("--pack", type=Path)
    parser.add_argument("--cpu", type=int, choices=trial_worker.CPUS)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.prepare or args.register:
        if (args.cpu is not None or args.requests or bool(args.register) != bool(args.archive)
                or (args.archive and args.archive.exists())):
            parser.error("use --prepare PATH" + (" or --register PATH --archive NEW_FILE" if register else ""))
        return args
    if args.check and (args.requests or args.archive):
        parser.error("use --requests and --archive with --pack only")
    if args.cpu is None or (args.pack and (not args.archive or not args.requests or args.archive.exists())):
        parser.error("supply --cpu, and --requests plus a new --archive when packing")
    return args


def check_capture(args, selected, specs, *, sources=None, server=trial_v15r1.SERVER):
    recorded = requests(args.check or args.requests, selected["grids"], sources=sources)
    require(recorded == [dict(case=s["case"], fixed=list(s["fixed"].values())) for s in specs],
            "different window requests")
    if args.pack:
        with args.pack.open("rb") as stream:
            meta, *rows = map(model.decode_report, stream)
        data = dict(meta=meta, rows=rows)
        count = validate(data, args.cpu, specs, set(), server=server)
        revision.write(args.archive, data)
        print(json.dumps(dict(cpu=args.cpu, trials=count, fingerprint=model.fingerprint(data))))


def register_requests(args, selected, pin, *, sources=None):
    if args.prepare:
        prepare(args.prepare, selected["grids"], sources=sources)
    rows = requests(args.prepare or args.register, selected["grids"], sources=sources)
    data = dict(selection=selected, requests=rows)
    digest = model.fingerprint(data)
    require(digest == pin, "different rebuilt window registration")
    if args.register:
        revision.write(args.archive, data)
    print(digest)


def main():
    args = arguments(__doc__, register=True)
    if args.prepare or args.register:
        register_requests(args, selection(), REQUESTS_SHA256)
    else:
        check_capture(args, *registered())


if __name__ == "__main__":
    main()
