"""Compare identical solver inputs under fixed and randomized address layouts."""
from collections import defaultdict
import json
import random

from collect import require, uint
from . import benchmark, default_model as model, independent, revision, solver_matrix
from .workspace_paths import span

ARCHIVE = model.HERE / "solver-layout.json.gz"
TURNS = 24
SELECTION = "5174b814a41e6da69c1a683a8a3e975f71e252505f00c3b5ecec12657a1f122e"


def selection(data):
    """Pair every high-spread case with its other implementation in the same language."""
    require(model.fingerprint(data) == SELECTION, "different layout selection runs")
    high = set()
    for run in data.values():
        for estimates in run["estimates"].values():
            for index, values in enumerate(estimates):
                # Compare with 1% before rounding. Each build supplied four calls.
                middle = sum(sorted(values)[1:3])
                if 200 * (max(values) - min(values)) > middle:
                    high.add(index)
    specs = [row for row, _, _ in solver_matrix.registration()]
    pairs = []
    for index in sorted(high):
        case = specs[index]
        other, = (i for i, row in enumerate(specs)
                  if row["input_sha256"] == case["input_sha256"] and row["language"] == case["language"]
                  and row["algorithm"] != case["algorithm"])
        pairs.extend((index, other))
    require(len(set(pairs)) == len(pairs) == 12, "different matched solver inputs")
    return specs, pairs


def schedule(indices):
    for turn in range(TURNS):
        order = indices.copy()
        random.Random(345 + turn).shuffle(order)
        for layout in (("fixed", "random") if turn % 2 == 0 else ("random", "fixed")):
            for i in order:
                for clock in ((True, False) if (i + turn) % 2 else (False, True)):
                    yield turn, layout, i, clock


def score(data):
    prices = model.read_model()
    specs, pairs = selection(data["selection"])
    meta = data["meta"]
    indices = [uint(d["index"], "solver index") for d in meta["inputs"]]
    require(len(indices) == len(pairs) and sorted(zip(indices[::2], indices[1::2])) ==
            sorted(zip(pairs[::2], pairs[1::2])), "unmatched solver selection")
    for i, record in zip(indices, meta["inputs"], strict=True):
        require(all(record[k] == specs[i][k] for k in ("case", "binary_sha256", "input_sha256",
                                                        "expected_sha256")), "different solver registration")
    require(meta["engine"] == revision.engine() and meta["client_source"] == model.NEW_SOURCE
            and meta["model"] == model.fingerprint(prices) and meta["request_sha"] == solver_matrix.ORDINARY
            and meta["env"] == benchmark.overhead.CHILD_ENV and meta["turns"] == TURNS
            and meta["cpu"] == 1 and meta["processor"] == "AMD EPYC 7B12"
            and meta["clocks"] == [False, True], "different solver layout setup")

    groups = defaultdict(list)
    for row, expected in zip(data["observations"], schedule(indices), strict=True):
        turn, layout, i, clock = expected
        require(type(row["clock"]) is bool and row["clock"] == clock
                and uint(row["turn"], "turn") == turn and uint(row["index"], "index") == i
                and row["layout"] == layout and row["case"] == specs[i]["case"], "different solver order")
        split = row["split"]
        require(uint(split["mappings"], "mappings") and uint(split["map_bytes"], "map bytes"),
                "empty solver layout")
        if clock:
            before, after = (uint(split[k], k) for k in ("before", "after"))
            require(before and after and before + after == row["instructions"], "inconsistent read boundary")
        else:
            require(uint(split["instructions"], "plain instructions") == row["instructions"],
                    "inconsistent plain count")
        work = independent.validate_activity(row, model.NEW_SOURCE)
        groups[layout, clock, i].append((row, model.estimate_ns(work, prices)))

    results = dict(launches=len(data["observations"]), inputs=len(indices))
    for layout in ("fixed", "random"):
        results[layout] = {}
        for clock, label in ((False, "plain"), (True, "live")):
            cases = []
            for i in indices:
                rows, ns = zip(*groups[layout, clock, i], strict=True)
                item = dict(case=specs[i]["case"], selected=i in indices[::2],
                            distinct_instructions=len({r["instructions"] for r in rows}),
                            distinct_estimates=len(set(ns)), span_pct=span(ns))
                if clock:
                    for part in ("before", "after"):
                        item[part] = len({r["split"][part] for r in rows})
                cases.append(item)
            results[layout][label] = dict(cases=cases, max_pct=max(c["span_pct"] for c in cases),
                                          unchanged=sum(c["distinct_estimates"] == 1 for c in cases))
    return results


if __name__ == "__main__":
    print(json.dumps(score(revision.read(ARCHIVE)), indent=2))
