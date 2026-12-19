"""Test the same ordinary estimate on additional registered Milan inputs."""
import argparse
import importlib
import json
import os
from pathlib import Path
from statistics import median
import tempfile

from . import benchmark, default_model as model, independent, peer, reference_screen, revision, validation
from collect import require, uint

AONOHAKO_PANELS = ("component_holdout", "paired_limits", "named_inputs", "deadline_holdout",
                   "margin_holdout", "worker_holdout", "envelope_holdout", "corpus_transfer", "radix_holdout",
                   "milan_transfer", "clock_holdout", "shape_holdout", "inventory_holdout", "size_holdout")
FIRST = ("query_order", "division", "contest_transfer")
SECOND = ("divide_controls", "paired_limits", "component_holdout")
PANELS = (*FIRST, "divide_controls", "native_holdout", "contest_holdout", *AONOHAKO_PANELS,
          "alternative_holdout", "order_holdout", "relaxation_holdout", "capacity_holdout", "layout_holdout",
          "width_holdout")
PREVIOUS = "45fd51e90f95e52b6d18cf2ec315f698103afe04"
PREVIOUS_CLIENT = "0d4dfb95598bbe0595530135461dbfd71ae9b6cee3436b7687b98ba1a4aa9b07"
BEFORE_LOOPS = "4d0d177e901fd9a9c7aa448480b5e150c9beccfa"
BEFORE_LOOPS_CLIENT = "10101bb80b8f10345052a782e8b8c1e4353bcd78524f3b397618334621d8b161"
BEFORE_HOPS = "95e762cc0ddfaef8578fe365d8dd1dad6fa089a0"
BEFORE_HOPS_CLIENT = "f1756bbb00436def615f933e74a62edb016783f13887d77a913efbf287501abd"
BEFORE_PAIRS = "ef7d6fb222bf1edfcb21f867fb56e76cee15cb57"
BEFORE_PAIRS_CLIENT = "00acc9bec9b276d2767c2a1c47cbd761173a2b943d374f259e7acfde1de7f527"
BEFORE_INTERVALS = "ee65cdd36657144efd89b5aa104b03e1a61390d1"
BEFORE_INTERVALS_CLIENT = "3c55f3a6a678252f06ac31959833fcc917e2058073d3a38765ada20e2c668043"
BEFORE_ROWS = "6b225bce8ad32170ac1a7f68c5b6c8fb76f4887d"
BEFORE_ROWS_CLIENT = "b864e38143d5b2749c717d4192d44b6ff31e4dc66f8137ba14f025f5b6b4ac82"
BEFORE_SCALAR = "9d0c415c1f7487f28a0cb5732a8fdbf8e459f9da"
BEFORE_SCALAR_CLIENT = "b84f01f8d28a448aa2f7067b24f90db9b265bbbb6398fa25da2f893073d083eb"
BEFORE_SPACING = "dcb0d791eaad54bb26103b129347295284887e8b"
BEFORE_SPACING_CLIENT = "060cadfe7bbc3b16874e68f2abb63271c7c22f1a1f6d7c359ae8bbe31abfae25"
BEFORE_INDEXED = "1975d67e78f31e8e0849b92d282e0401b07ec5ee"
BEFORE_INDEXED_CLIENT = "faccde30896b1b407ad0abe8c95df87863763f4c4b75facd585c2e60dfb18499"
BEFORE_ALIGNMENT = "1084552646f876d90df7be2a2c878bcbaacb7fbe"
BEFORE_ALIGNMENT_CLIENT = "506a654c1d0a7fdc9db1e0c4bcce637ea694bd256b23faa357d10980f12e30d4"
BEFORE_COMPARISONS = "96ab471c9dc6bee84aa8ccdc785a950076f93928"
BEFORE_COMPARISONS_CLIENT = "efc5fa1889d2bdd4bc7cf623bb4b1a7aaef27bcee2dda699af45b9174b819871"
BEFORE_RECURRENCES = "e475bffa6a51a5953da763c1165556cd3b6514aa"
BEFORE_RECURRENCES_CLIENT = "99b01d0c482d353f38a22ccca90ab2963023c8a0bce6365701919ccb67e998c6"
THIRD = ("native_holdout", "named_inputs")
FOURTH = ("contest_holdout", "deadline_holdout")
FIFTH = ("margin_holdout", "alternative_holdout")
SIXTH = ("order_holdout", "relaxation_holdout", "radix_holdout", "milan_transfer")
SEVENTH = ("capacity_holdout", "layout_holdout", "clock_holdout")
EIGHTH = ("shape_holdout", "inventory_holdout", "size_holdout", "width_holdout")
REVISITED = (FIRST + SECOND + THIRD + FOURTH + FIFTH +
             ("worker_holdout", "envelope_holdout", "corpus_transfer") + SIXTH + SEVENTH + EIGHTH)
PROTOTYPES = {
    "native_holdout": "2230e880f6c51caabf9f40eadad407fa88f27749d3f83a042b23f8f30e423a4f",
    "named_inputs": "c59086b2065cc05abfd3aff588a3aec3296db39b9a1a145941d7c58cc974aacd",
    "branch_holdout": "ffe3bceb6037c01971cae5976be3cb3558eb7c02d139fbff5aa9d442811d1274",
}


def earlier_observations(name, data, field):
    """Replay only the three sealed captures made before bounded hops.

    This prototype charged the full area price on every distant pair.
    A zero discount reproduces that price. Never accept this shorter
    activity schema on the report path or infer a missing counter there.
    """
    require(model.fingerprint(data) == PROTOTYPES[name], "different prototype capture")
    return [dict(r, activity=dict(r["activity"], bounded_hops=0))
            if r.get("activity", {}).get("version") == 2 else r for r in data[field]]


def identity(panel, *, previous=False):
    engine = revision.engine()
    source = model.NEW_SOURCE
    if previous:
        name = panel.__name__.rsplit(".", 1)[-1]
        require(name in REVISITED, "no previous capture for this panel")
        if name in FIRST:
            source, engine["client"] = PREVIOUS, PREVIOUS_CLIENT
        elif name in SECOND:
            source, engine["client"] = BEFORE_LOOPS, BEFORE_LOOPS_CLIENT
        elif name in THIRD:
            source, engine["client"] = BEFORE_HOPS, BEFORE_HOPS_CLIENT
        elif name in FOURTH:
            source, engine["client"] = BEFORE_PAIRS, BEFORE_PAIRS_CLIENT
        elif name in FIFTH:
            source, engine["client"] = BEFORE_INTERVALS, BEFORE_INTERVALS_CLIENT
        elif name in SIXTH:
            source, engine["client"] = BEFORE_ALIGNMENT, BEFORE_ALIGNMENT_CLIENT
        elif name in SEVENTH:
            source, engine["client"] = BEFORE_COMPARISONS, BEFORE_COMPARISONS_CLIENT
        elif name in EIGHTH:
            source, engine["client"] = BEFORE_RECURRENCES, BEFORE_RECURRENCES_CLIENT
        elif name == "worker_holdout":
            source, engine["client"] = BEFORE_ROWS, BEFORE_ROWS_CLIENT
        elif name == "envelope_holdout":
            source, engine["client"] = BEFORE_SCALAR, BEFORE_SCALAR_CLIENT
        else:
            source, engine["client"] = BEFORE_SPACING, BEFORE_SPACING_CLIENT
    return dict(engine=engine, source=source, model_sha256=model.FROZEN_SHA256,
                reference_sha256=panel.REFERENCE, clock=True, aslr_disabled=True, client_options=benchmark.CLIENT)


def prior_capture(panel):
    data = revision.read(panel.ARCHIVE.with_name("before-" + panel.ARCHIVE.name))
    require(model.exact_object(data["meta"], identity(panel, previous=True)), "different prior client")
    return data


def check_registration(panel, rows):
    require(model.fingerprint(rows) == panel.REFERENCE, "different native reference")
    pairs = {(r["binary_sha256"], r["input_sha256"]) for r in rows}
    require(len(rows) == len(pairs) == len({r["case"] for r in rows}), "repeated registration")


def check_reference(panel, rows):
    check_registration(panel, rows)
    for row in rows:
        require(row["gce_samples_ns"] and all(uint(ns, "native time") > 0 for ns in row["gce_samples_ns"]),
                "empty native measurement")


def capture(args, panel, rows, *, check=check_reference):
    check(panel, rows)
    os.sched_setaffinity(0, {args.cpu})
    clients = {"v14": args.v14, "v15": args.client}
    independent.verify_installation(args, clients, revision.engine())
    with tempfile.TemporaryDirectory() as tmp:
        measured = revision.measure(args, Path(tmp), clients, panel.inputs(rows, args))
    independent.verify_installation(args, clients, revision.engine())
    host = benchmark.overhead.host_identity(args.cpu)
    return dict(meta=identity(panel), host=host["cpu"]["model name"], cpu=args.cpu, reference=rows, measured=measured)


def identical_features(rows):
    """Find the widest native separation at each repeated counter vector."""
    groups = {}
    for row in rows:
        key = tuple(sorted(model.features(row).items()))
        groups.setdefault(key, []).append(row)
    result = []
    for key, group in groups.items():
        if len(group) < 2:
            continue
        fast = min(group, key=lambda r: max(r["gce_samples_ns"]))
        slow = max(group, key=lambda r: min(r["gce_samples_ns"]))
        a, b = max(fast["gce_samples_ns"]), min(slow["gce_samples_ns"])
        if a >= b:
            continue
        # Any estimate shared by both inputs needs (1 + e)a >= (1 - e)b.
        # Use the closest two readings, even when the medians are farther apart.
        result.append(dict(features=len(key), fast=fast["case"], slow=slow["case"],
                           fastest_slow_ns=b, slowest_fast_ns=a,
                           minimum_worst_error_pct=round(100 * (b - a) / (b + a), 4),
                           incompatible_30pct=7 * b > 13 * a))
    return result


def validated_rows(panel, data, *, previous=False, check=check_reference):
    require(model.exact_object(data["meta"], identity(panel, previous=previous)) and uint(data["cpu"], "cpu") >= 0
            and isinstance(data["host"], str) and data["host"], "different transfer capture")
    check(panel, data["reference"])
    name = panel.__name__.rsplit(".", 1)[-1]
    prototype = previous and name in THIRD
    measured = earlier_observations(name, data, "measured") if prototype else data["measured"]
    return revision.attach(data["reference"], measured, source=data["meta"]["source"])


def score(panel, data, prices, *, previous=False):
    rows = validated_rows(panel, data, previous=previous)
    predictions = validation.times(rows, prices)
    estimates = predictions["ordinary"]
    errors = sorted((dict(case=r["case"], native_ns=median(r["gce_samples_ns"]), estimate_ns=ns)
                     for r, ns in zip(rows, estimates, strict=True)),
                    key=lambda c: abs(c["estimate_ns"] / c["native_ns"] - 1), reverse=True)
    return dict(work=peer.compare(rows, predictions["work"]), ordinary=peer.compare(rows, estimates),
                reference_screen=reference_screen.screen(rows, estimates), largest_relative_errors=errors[:3],
                comparisons=panel.comparisons(rows, estimates), identical_features=identical_features(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=PANELS)
    parser.add_argument("--archive", type=Path)
    for name in ("drrun", "v14", "client", "sources", "libdir"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--timeout", type=int, default=900)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-references", action="store_true")
    mode.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    panel = importlib.import_module("." + args.panel, __package__)
    path = args.archive or panel.ARCHIVE
    if args.verify_references or args.capture:
        if args.panel in AONOHAKO_PANELS:
            if args.sources is None:
                parser.error("supply the Aonohako checkout with --sources")
            rows = panel.references(args.sources)
        else:
            rows = panel.references()
        if args.verify_references:
            check_reference(panel, rows)
            print(panel.REFERENCE)
            return
        if None in (args.client, args.drrun, args.v14, args.cpu) or path.exists():
            parser.error("capture requires --cpu, --client, --v14, --drrun and a new archive path")
        data = capture(args, panel, rows)
    else:
        data = revision.read(path)
    result = score(panel, data, validation.candidates())
    if args.capture:
        revision.write(path, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
