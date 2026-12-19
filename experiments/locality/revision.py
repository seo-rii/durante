"""Measure the revised ordinary client on the original registrations.

Post-hoc comparison. The new counters never enter the fit or penalty search.
A fresh run needs the archived inputs and four v15-only native_panel captures.
Replay needs only the checked-in observations.
"""
import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import tempfile

from . import benchmark, boundary_panel, chain_forms, contest, default_model as model
from . import dependency_controls, independent, validation
from collect import require, uint


ARCHIVE = model.HERE / "revision.json.gz"
BASELINE = model.HERE / "matched.json.gz"
PANELS = ("native", "fresh", "atlas", "refine")
JOIN = ("case", "binary_sha256", "input_sha256")
OBSERVED = ("arm", "cpu_ns", "wall_ns", *model.native.BASE, "activity", "locality")


def engine(*, baseline=False):
    original = model.read_model()["engine"]
    return original if baseline else dict(original, client=model.NEW_CLIENT)


def contract(*, baseline=False):
    return dict(independent.contract(current=not baseline), client=engine(baseline=baseline)["client"],
                source_commit=model.SOURCE if baseline else model.NEW_SOURCE,
                panels=list(PANELS) + ["independent", "contest"],
                reference_sha256=[model.native.REFERENCE, model.native.FRESH, model.native.ATLAS,
                                  model.native.REFINE, independent.REFERENCE, contest.REFERENCE])


def compact(spec, observation, *, source=None):
    require(observation["case"] == spec["case"], "case changed while measuring")
    independent.validate_activity(observation, model.NEW_SOURCE if source is None else source)
    fields = OBSERVED + (model.native.REP_FIELDS if "rep_locality" in observation else ())
    return {**{k: spec[k] for k in JOIN}, **{k: observation[k] for k in fields}}


def attach(original, measured, *, baseline=False, source=None):
    """Require the complete ordered cohort. Do not reuse an old paired cost."""
    if baseline:
        require(source is None or source == model.SOURCE, "different baseline source")
        source = model.SOURCE
    elif source is None:
        source = model.NEW_SOURCE
    rows = []
    fields = {*JOIN, *OBSERVED}
    if source != model.SOURCE:
        fields.update(model.native.REP_FIELDS)
    for old, row in zip(original, measured, strict=True):
        require(set(row) == fields and all(row[k] == old[k] for k in JOIN),
                "measurement identity mismatch")
        independent.validate_activity(row, source)
        metadata = {k: v for k, v in old.items()
                    if k not in independent.MEASURED and k not in model.native.REP_FIELDS}
        rows.append(dict(metadata, **row))
    return rows


def validate(data, *, baseline=False):
    require(set(data) == {"meta", "hosts", "development", "independent", "contest", "chains", "dependencies"}
            and model.fingerprint(data["meta"]) == model.fingerprint(contract(baseline=baseline)),
            "incompatible revised capture")
    hosts = data["hosts"]
    require(set(hosts) == {*PANELS, "validation"} and all(
        set(h) == {"model", "kernel", "cpu"} and uint(h["cpu"], "cpu") >= 0 and
        all(isinstance(h[k], str) and h[k] for k in ("kernel", "model")) for h in hosts.values()),
        "invalid host")
    source = data["meta"]["source_commit"]
    for control in ("chains", "dependencies"):
        for row in data[control]["rows"]:
            if row["arm"] == "v15":
                independent.validate_activity(row, source)
    original = model.training()[1]
    development = attach(original, data["development"], baseline=baseline)
    external = attach(independent.load(validation.INPUTS)[1], data["independent"], baseline=baseline)
    deadlines = attach(contest.read(), data["contest"], baseline=baseline)
    # These six were part of the 54 requests. Use the same observations
    # for the original two-limit slice without executing a solver twice.
    by_case = {r["case"]: r for r in deadlines}
    limits = boundary_panel.load(validation.LIMITS, validation.INPUTS)[1]
    six = attach(limits, [compact(r, by_case[r["case"]], source=source) for r in limits], baseline=baseline)
    return original, development, external, deadlines, six


def splits(original, current, anchors, *, by_problem=False):
    """Exclude a whole acquisition or problem from both penalty selection and fitting.

    Expanded, long and transfer share solvers. Keep them together in the
    original native panel. Predictions always use current counters.
    """
    def group(row):
        if by_problem:
            return row["problem"]
        source = row["panel"]
        return "native" if source in ("expanded", "long", "transfer") else source

    require(len(original) == len(current) and all(
        all(a[k] == b[k] for k in model.native.IDENTITY) for a, b in zip(original, current)),
        "different fold registrations")
    groups = sorted(set(map(group, original))) if by_problem else PANELS
    require("all" not in groups and set(map(group, original)) == set(groups), "incomplete panel folds")
    calibration = [*anchors, *model.area_walks()]
    for k in model.IDENTIFIERS:
        used = {r[k] for r in calibration if k in r}
        require(used.isdisjoint(r[k] for r in original), "shared calibration " + k)
    for key in groups:
        train = [r for r in original if group(r) != key]
        rows = [r for r in current if group(r) == key]
        model.distinct(train, rows)
        yield key, train, rows


def read(path=ARCHIVE):
    return json.loads(gzip.decompress(path.read_bytes()), object_pairs_hook=model.unique)


def score(data, *, baseline=False):
    original, development, external, deadlines, six = validate(data, baseline=baseline)
    frozen = model.read_model()
    require(model.calibrate(frozen["engine"], original) == frozen, "calibration changed")
    anchors = model.calibration_walks(frozen["engine"])
    base, estimates = model.fit(original, anchors=anchors, cross_fit=True)
    fitted, revised = model.fit(original, anchors=anchors, cross_fit=True, comparison_rows=development)
    require(base == fitted and base["prices"] == frozen["prices"], "changed prices")
    prices = {"ordinary": frozen}
    identity = engine(baseline=baseline)
    return dict(model_sha256=model.fingerprint(frozen), client=identity["client"],
                development=model.evaluate(original, {"original": estimates, "recaptured": revised})["scores"],
                external=validation.compare(external, prices),
                limits=validation.verdicts(six, prices)["ordinary"],
                contest=contest.score(deadlines, frozen),
                chains=chain_forms.score(data["chains"], dict(frozen, engine=identity)),
                dependencies=dependency_controls.score(data["dependencies"],
                                                       dependency_controls.registrations(), revised=not baseline))


def compare(before, after):
    """Separate the change of client from differences in launch layout."""
    validate(before, baseline=True)
    validate(after)
    require(before["hosts"] == after["hosts"], "different host assignments")
    result = {}
    for group in ("development", "independent", "contest"):
        pairs = list(zip(before[group], after[group], strict=True))
        result[group] = dict(n=len(pairs),
                             changed={key: sum(r[key] != s[key] for r, s in pairs)
                                      for key in (*model.native.BASE, "locality", "activity")},
                             exact_work_changes=[r["case"] for r, s in pairs
                                                 if any(r[k] != s[k] for k in model.native.BASE)])
    return result


def development_rows(directory, hosts, *, baseline=False):
    result = []
    identity = engine(baseline=baseline)
    source = model.SOURCE if baseline else model.NEW_SOURCE
    for group in PANELS:
        meta, rows = model.native.load(directory / (group + ".jsonl"), group)
        require("v14" not in meta and meta["clock"] is True and meta["client_options"] == ["-rep_bytes"]
                and all(meta[k] == identity[k] for k in ("client", "drrun", "core")),
                "wrong development engine")
        hosts[group] = {k: meta[k] for k in ("model", "kernel", "cpu")}
        result.extend(compact(r, r, source=source) for r in rows)
    return result


def measure(args, work, clients, cases, *, source=None):
    """Execute each registered binary/input once with the ordinary live clock."""
    benchmark.overhead.MAX_CAPTURE = 8 << 20
    target = work / "Main"

    results = []
    for spec, binary, stdin in cases:
        require(benchmark.sha(binary) == spec["binary_sha256"]
                and benchmark.sha(stdin) == spec["input_sha256"], "different binary or input")
        with target.open("xb") as stream:
            stream.write(binary)
        try:
            target.chmod(0o700)
            case = benchmark.Case(target, stdin, spec["expected_sha256"])
            run = benchmark.measure(spec["case"], case, "v15", args.drrun, clients, True, timeout=args.timeout)
            results.append(compact(spec, run, source=source))
        finally:
            target.unlink()
    return results


def capture(args, work):
    host = benchmark.overhead.host_identity(args.cpu)
    hosts = dict(validation=dict(cpu=args.cpu, kernel=host["kernel"], model=host["cpu"]["model name"]))
    clients = {"v15": work / "libdurante.so", "v14": args.v14}
    shutil.copyfile(args.client, clients["v15"])
    os.sched_setaffinity(0, {args.cpu})
    identity = engine(baseline=args.baseline)
    independent.verify_installation(args, clients, identity)
    require(benchmark.CLIENT == ["-rep_bytes"], "wrong ordinary client arguments")

    cases = list(independent.registered(args))
    require(independent.reference([r for r, _, _ in cases], args.existing) == independent.REFERENCE,
            "changed timing registrations")
    source = model.SOURCE if args.baseline else model.NEW_SOURCE
    external = measure(args, work, clients, cases, source=source)
    del cases
    requests = contest.registered(args.aonohako, args.payload)
    require(contest.reference([r for r, _, _ in requests]) == contest.REFERENCE, "changed verdict registrations")
    deadlines = measure(args, work, clients, requests, source=source)
    del requests
    chains = chain_forms.capture(work, args)
    controls = dependency_controls.registrations()
    folder = work / "dependencies"
    folder.mkdir()
    binaries = dependency_controls.build(folder, controls)
    dependencies = dependency_controls.capture(args, folder, controls, binaries, revised=not args.baseline)
    independent.verify_installation(args, clients, identity)
    return dict(meta=contract(baseline=args.baseline), hosts=hosts, independent=external, contest=deadlines,
                chains=chains, dependencies=dependencies)


def write(path, data):
    with path.open("xb") as stream:
        stream.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--baseline", action="store_true", help="use the original client for a matched comparison")
    parser.add_argument("--compare", type=Path, help="compare against this matched original-client archive")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true", help="record validation and controls")
    mode.add_argument("--combine", type=Path, help="join validation capture with --panels")
    parser.add_argument("--panels", type=Path, help="directory of four development JSONL files")
    for name in (*independent.ROOTS, "payload", "drrun", "v14", "client"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    args.archive = args.archive or (BASELINE if args.baseline else ARCHIVE)
    if args.compare and (args.baseline or (args.capture and not args.panels)):
        parser.error("compare needs a complete revised capture")
    if (args.capture or args.combine) and args.archive.exists():
        parser.error("choose an unused --archive")
    if args.capture:
        if not all(getattr(args, k) for k in (*independent.ROOTS, "payload", "drrun", "v14", "client")):
            parser.error("supply all fixture roots and tools")
        if args.cpu not in os.sched_getaffinity(0):
            parser.error("CPU outside allowed affinity")
        args.existing, args.timeout = model.HERE, 900
        with tempfile.TemporaryDirectory() as folder:
            data = capture(args, Path(folder))
        if not args.panels:
            write(args.archive, data)
            return
    elif args.combine:
        if not args.panels:
            parser.error("use --combine with --panels")
        data = read(args.combine)
    else:
        if args.panels:
            parser.error("use --panels with --capture or --combine")
        data = read(args.archive)
    if args.capture or args.combine:
        data["development"] = development_rows(args.panels, data["hosts"], baseline=args.baseline)
    results = score(data, baseline=args.baseline)
    if args.compare:
        results["matched"] = compare(read(args.compare), data)
    if args.capture or args.combine:
        write(args.archive, data)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
