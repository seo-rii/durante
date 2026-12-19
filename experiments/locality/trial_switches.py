"""Does the faster method change when only the input changes?"""
import argparse
from collections import Counter, defaultdict
import json

from . import trial_growth as growth, trial_replay as replay, trial_worker as worker
from collect import require

READINGS = worker.READINGS
TARGETS = (growth.DIRECT, growth.WORKER)
RESULTS = ("correct_switch", "correct_same", "missed_switch", "false_switch",
           "inverted_switch", "inverted_same", "tie_or_split")


def rectangles(name, panel):
    """One method pair at two inputs, never another copy from the second method."""
    base, plus = (panel["arms"][key] for key in ("base", "plus"))
    axes = replay.AXES[name]
    require(axes[0] == "methods" and all(base[k]["pairs"] == plus[k]["pairs"] for k in axes),
            "mismatched comparison grids")
    pairs = plus["methods"]["pairs"]
    mate = dict(pairs)
    keys = {k for pair in pairs for k in pair}
    require(len(keys) == 2 * len(pairs) and keys == base["timings"].keys() == plus["timings"].keys(),
            "methods must partition the inputs")
    require(all(a.split("/", 1)[1] == b.split("/", 1)[1] for a, b in pairs), "different method input")
    seen = set()
    for axis in axes[1:]:
        if axis in ("sizes", "queries"):
            edges = [(a, b) for _, a, b in growth.endpoints(
                {name: panel}, axis=axis, column=1 if axis == "sizes" else 2)]
        else:
            edges = plus[axis]["pairs"]
        left = [(x, y) for x, y in edges if x in mate]
        require(len(edges) == 2 * len(left)
                and all(y in mate and x != y and x.split("/")[0] == y.split("/")[0] for x, y in left)
                and set(map(tuple, edges)) == set(left) | {(mate[x], mate[y]) for x, y in left},
                "missing or unmatched input edge")
        for x, y in left:
            rectangle = ((x, mate[x]), (y, mate[y]))
            identity = frozenset([x, y])
            require(identity not in seen, "duplicate input comparison")
            seen.add(identity)
            yield axis, rectangle


def winner(left, right, key):
    """A tie or disagreement between CPUs has no winner."""
    require(len(left) == len(right) == len(worker.CPUS), "missing comparison CPU")
    signs = set()
    for a, b in zip(left, right, strict=True):
        x, y = a[key], b[key]
        require(type(x) is type(y) is int and min(x, y) > 0, "invalid clock")
        if x == y or key in TARGETS and 4 * max(x, y) < 5 * min(x, y):
            signs.add(None)
        else:
            signs.add(int(x > y))
    return signs.pop() if len(signs) == 1 else None


def classify(actual, predicted):
    changed = actual[0] != actual[1]
    if None in predicted:
        return "tie_or_split"
    if predicted == actual:
        return "correct_switch" if changed else "correct_same"
    if predicted[0] != predicted[1]:
        return "inverted_switch" if changed else "false_switch"
    return "missed_switch" if changed else "inverted_same"


def summary(panels, specs, observed):
    """Use the common uncensored worker subset for both reference clocks."""
    _, _, clocks = growth.rows(panels, specs, observed)
    files = {(s["problem"], s["label"]): s["binary_sha256"] for s in specs}
    total = Counter(rectangles=0, outside_worker=0, censored=0)
    results = {}
    for target in TARGETS:
        results[target] = dict(unresolved=0, same=0, switches=0, details=[],
                               readings={key: Counter(dict.fromkeys(RESULTS, 0)) for key in READINGS})
    correct = {t: defaultdict(list) for t in TARGETS}
    for name, panel in panels.items():
        for axis, pairs in rectangles(name, panel):
            total["rectangles"] += 1
            cases = [[(name, label) for label in pair] for pair in pairs]
            if any(k not in files for pair in cases for k in pair):
                total["outside_worker"] += 1
                continue
            binaries = [tuple(files[k] for k in pair) for pair in cases]
            require(binaries[0] == binaries[1] and len(set(binaries[0])) == 2, "different executable pair")
            if any(k not in clocks for pair in cases for k in pair):
                total["censored"] += 1
                continue
            winners = {k: [winner(clocks[a], clocks[b], k) for a, b in cases] for k in (*TARGETS, *READINGS)}
            for target, result in results.items():
                actual = winners[target]
                if None in actual:
                    result["unresolved"] += 1
                    continue
                changed = actual[0] != actual[1]
                result["switches" if changed else "same"] += 1
                scores = {k: classify(actual, winners[k]) for k in READINGS}
                for key, value in scores.items():
                    result["readings"][key][value] += 1
                if changed:
                    result["details"].append(dict(problem=name, axis=axis, pairs=pairs, winners=winners))
                    correct[target][tuple(sorted(binaries[0]))].append(scores)
    for target, result in results.items():
        groups = correct[target]
        result["distinct_switches"] = dict(n=len(groups), **{
            key: sum(all(row[key] == "correct_switch" for row in group) for group in groups.values())
            for key in READINGS
        })
        require(sum(result[k] for k in ("unresolved", "same", "switches")) ==
                total["rectangles"] - total["censored"] - total["outside_worker"], "missing comparison")
    return dict(total, **results)


def score(campaign=None):
    if campaign is None:
        from . import phase_replay
        campaign = phase_replay.FEEDBACK
    panels, specs, observed = worker.campaign_inputs(campaign)
    return dict(authority="diagnostic_only", candidate=campaign.candidate,
                **summary(panels, specs, observed))


if __name__ == "__main__":
    from . import phase_replay

    parser = argparse.ArgumentParser(description=__doc__)
    phase_replay.select_campaign(parser)
    parser.set_defaults(campaign=phase_replay.FEEDBACK)
    selected = parser.parse_args().campaign
    print(json.dumps(score(selected), indent=2, allow_nan=False))
