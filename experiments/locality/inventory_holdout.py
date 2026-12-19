"""Unseen minimum-coin inputs for three registered static C++ solvers on Milan.

Five historical experiments timed 70 ELF/input pairs on two boots each.
The loop study also profiled 26 historical pairs without standalone runs.
Exclude these controls and all three solvers on the previously enrolled
loop-large-modular input. Keep every native repetition on the remaining
67 pairs, including the four short-clock anchors. Their historical split
has no role in the frozen estimator.
"""
from functools import cache

from . import clock_holdout, deadline_holdout as deadline, default_model as model, shape_holdout as shape
from .archive_panel import verified
from .order_holdout import comparisons as comparisons
from .shape_holdout import Registration
from collect import require


ARCHIVE = model.HERE / "inventory-holdout.json.gz"
REFERENCE = "e78a4b3b24cfe9d0ccfc739d215007862c0daef4731f582d2cb3da7c96b531f1"
TRANSFER, LOOP = "contest_coin_transfer", "contest_loop_clock"
SHORT, FILL, FALLBACK = "frontier_short_clock", "frontier_fill_clock", "residue_fallback_clock"
SOURCES = {s: shape.SOURCES[s] for s in ("bundles", "residue", "frontier")}
PANELS = {
    TRANSFER: Registration(
        12, 5, "be413393052d9f3f3210ce106e7647c68789ce01",
        "fe9e3751caed6c2f62e35d69fe9c320d94cd05ef69e3ab58ebc7de22f3503216",
        "be971d5bd23f6e7f381ac45be2a9e911b88e15245ec1c63ede05e01a26f07c1e",
        "144bfea5fc71a9f1c308cbdb2298a88ffe2a3f302ae95db28c34e4c6b843cd10",
        "eed4c0f583db12d58d8279152b4fd4c48d41f18984936f605857847c22533b66",
        stores_order=False),
    LOOP: Registration(
        18, 5, "623e885a6932108ebd9dfbdaaa8540a97bfa605d",
        "1321ef94261089a84d48466fae4024ce5e23829ef68d30fa22288bbfea47873b",
        "24c62f7c990c5048c18abdc779c293e1656224377619d891dd22e5e13d63180d",
        "a127e9925aaee00f800e6d5098f288e13b35961110b84d44be35278eb743ec26",
        "5f4477e1d7d1dc9d4541e9956ff88a86e9ac2885c6971ade9fac80cd5badefbd",
        stores_order=False, history=26),
    SHORT: Registration(
        16, 9, "ffe7117907041037b69126ded2d9f5e2d4c2a7b8",
        "36a206d7610d3d89abffead1476ff3066a469f33da3539d322369146632c379f",
        clock_holdout.COIN_ORACLE,
        "a701bc3a42053c4fc8df9a1240114a62d7c38e969a28b950cf06b37a06723067",
        "bd312e40e8785d3631470b5463ae1b30982a9d160cbebb5c6721f5a55c7250e1",
        stores_order=False),
    FILL: Registration(
        12, 9, "71ae46bd8ca82fc6c89ab686c8d051d49de73b1f",
        "f79a86b57b904d695d24048e90b4e1771546bd6d0b1ac7a1cbc3780c140bef0f",
        "72df09f713d0bd3a238097d727ee79b48e3d94914e172f263ed7a41b1c5e7d8a",
        "e82ee7799fc8660b238cb303c4d57801f6b858c19ac37e5f12db8a8fa4048ce7",
        "97ac78b4b66674d86429c9d6d13fec225b25ba2bb7759cb21b613f782de5b50c"),
    FALLBACK: Registration(
        12, 7, "57a1282e244d3416294612e826b42aa93b811855",
        "f0499f386b954b537582266f6c218170ca1666fcad6e95999b4390cdaa4f0cf8",
        "2cb090a4f7566f56f940c9b5986483e216a0ed440020318d26c517ad37f9a4bb",
        "d16be850bc97c14eab43655550ec01b079fb449f142503a86f2a78e38abb42b1",
        "9f72902c8abe62aed0f8b2f63ea0b12a954ba5500af17872e806f5c5e4e0c095",
        guest=FILL),
}


@cache
def workloads():
    """Keep immutable oracle bytes for both enrollment and packet assembly."""
    sizes = shape.corpus("contest_size_clock", shape.SIZE_ORACLE)
    shapes = shape.corpus(shape.SHAPE, shape.PANELS[shape.SHAPE].generator, sizes=sizes)
    transfer = shape.corpus(TRANSFER, PANELS[TRANSFER].generator,
                            minimum_coins=shapes.minimum_coins, bundle_iterations=shapes.bundle_iterations)
    # The loop generator also requests all four transfer inputs as history.
    transfer.cases = cache(transfer.cases)
    loop = shape.corpus(LOOP, PANELS[LOOP].generator, transfer=transfer, sizes=sizes, shapes=shapes)
    cases = []
    for panel, fixtures in ((TRANSFER, transfer), (LOOP, loop)):
        for name, row in fixtures.cases().items():
            for solver in row["solvers"]:
                cases.append((panel, name, solver, row["stdin"].encode(), row["expected_stdout"].encode()))
    short = shape.corpus(SHORT, PANELS[SHORT].generator)
    fill = shape.corpus(FILL, PANELS[FILL].generator, make_case=short.make_case)
    fallback = shape.corpus(FALLBACK, PANELS[FALLBACK].generator, optimum=short.optimum)
    for panel, fixtures in ((SHORT, short), (FILL, fill), (FALLBACK, fallback)):
        for row in fixtures.cases():
            solver = row.get("solver", "frontier")
            cases.append((panel, row["case"], solver, row["stdin"].encode(), row["expected_stdout"].encode()))
    return tuple(cases)


def _selection(prior):
    """Resolve the entire cohort from registration metadata before reading any trials."""
    binaries, previous = {b for b, _ in prior}, {s for _, s in prior}
    registrations, chosen, owners, added = {}, {}, {}, set()
    for panel, plan in PANELS.items():
        reg, files = shape.registration(panel, plan)
        registrations[panel] = reg
        for case in reg["cases"]:
            name, solver = case["case"], case["solver"]
            binary, stdin = files["bin/" + solver], files["inputs/" + name]
            require(binary in binaries and case["problem"] == "3610093" and case["input_sha256"] == stdin
                    and case["stdout_sha256"] == reg["expected"][name], "different inventory enrollment")
            pair = binary, stdin
            if case.get("split") == "history":
                require(pair in prior or pair in added, "unexpected inventory history")
                continue
            if stdin in previous:
                require(pair in prior and (panel, name) == (LOOP, "loop-large-modular"), "unexpected inventory overlap")
                continue
            require(pair not in added and owners.setdefault(stdin, (panel, name)) == (panel, name),
                    "repeated inventory pair or input")
            added.add(pair)
            chosen[panel, name, solver] = pair
    require(len(chosen) == len(added) == 67 and len(owners) == 49, "different inventory coverage")
    return registrations, chosen


def selected(prior):
    return set(_selection(prior)[1].values())


def enrolled_pairs(sources=None):
    prior = shape.enrolled_pairs(sources)
    pairs = prior | selected(prior)
    require(len(pairs) == 3328 and model.fingerprint(sorted(pairs)) ==
            "1f039aa74e8937c316f6f19736e66f159c07dcaab42569d1ad4c6164af59435d", "different inventory pairs")
    return pairs


def references(sources=None):
    registrations, chosen = _selection(shape.enrolled_pairs(sources))
    if sources is not None:
        shape.build_sources(sources, SOURCES, deadline.HEADERS)
    rows, hosts = [], set()
    cases = iter(workloads())
    for panel, reg in registrations.items():
        plan = PANELS[panel]
        first, second = shape.journals(panel, reg, plan, hosts)
        for case in reg["cases"]:
            name, solver = case["case"], case["solver"]
            key = panel, name, solver
            item = next(cases, None)
            require(item is not None and item[:3] == key, "different inventory order")
            verified(item[3], case["input_sha256"])
            verified(item[4], case["stdout_sha256"])
            if key not in chosen:
                continue
            binary, stdin = chosen[key]
            rows.append(dict(case=f"{panel}/{name}/{solver}", panel=panel, language="CPP20", problem=case["problem"],
                             pattern=name, solver=solver, original_split=case.get("split"),
                             source_sha256=SOURCES[solver], generator_sha256=plan.generator,
                             binary_sha256=binary, input_sha256=stdin,
                             expected_sha256=case["stdout_sha256"], gce_samples_ns=first[name, solver],
                             peer_samples_ns=second[name, solver]))
    require(next(cases, None) is None and model.fingerprint(rows) == REFERENCE, "different inventory references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different inventory holdout")
    require(args.sources is not None, "supply the pinned Aonohako sources")
    files = shape.build_sources(args.sources, SOURCES, deadline.HEADERS)
    enrolled = {(r["panel"], r["pattern"], r["solver"]) for r in rows}
    cases = (item for item in workloads() if item[:3] in enrolled)
    yield from shape.prepared(rows, args, cases, files, with_oracle=with_oracle)
