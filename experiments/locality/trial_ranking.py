"""Compare all four executable choices on one input and across a complete problem."""
import argparse
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, product
import json

from . import phase_replay, trial_growth as growth, trial_worker as worker
from collect import require

TARGETS = (growth.DIRECT, growth.WORKER)
SOURCES = (*TARGETS, *worker.READINGS)
TYPES = ("methods", "compilers", "crossed")


def build_grid(specs):
    """Match one stable set of four compiled programs to every input of a problem."""
    grid = defaultdict(dict)
    binaries = {}
    fingerprints = {}
    for spec in specs:
        name, label, method = spec["problem"], spec["label"], spec["method"]
        build, sep, sample = label.partition("/")
        compiler, dash, suffix = build.partition("-")
        require(sep and sample and compiler and dash and suffix == method, "wrong build label")
        key = name, sample
        case = spec["input_sha256"], spec["expected_sha256"], spec["input_bytes"]
        require(fingerprints.setdefault(key, case) == case, "different input or answer")
        digest = spec["binary_sha256"]
        require(binaries.setdefault((name, build), digest) == digest, "changed executable")
        require(build not in grid[key], "duplicate build")
        grid[key][build] = name, label
    builds = {}
    for (name, _), entries in grid.items():
        compilers, methods = zip(*(s.split("-", 1) for s in entries))
        require(len(set(compilers)) == len(set(methods)) == 2 and
                entries.keys() == {f"{c}-{m}" for c, m in product(compilers, methods)}, "incomplete four builds")
        require(len({binaries[name, b] for b in entries}) == 4, "repeated executable")
        require(builds.setdefault(name, entries.keys()) == entries.keys(), "different builds")
    return grid


def aligned(specs, clocks, *, sources=SOURCES):
    """Return complete four-way groups and their sums. Never drop just the slow build."""
    grid = build_grid(specs)
    require(clocks.keys() <= {k for group in grid.values() for k in group.values()}, "unknown observations")
    inputs, totals, missing = {}, {}, set()
    for (name, sample), entries in grid.items():
        if name not in totals:
            totals[name] = {b: [dict.fromkeys(sources, 0) for _ in worker.CPUS] for b in entries}
        if any(k not in clocks for k in entries.values()):
            missing.add(name)
            continue
        runs = {b: clocks[k] for b, k in entries.items()}
        for build, pair in runs.items():
            require(len(pair) == len(worker.CPUS), "missing CPU")
            for row, total in zip(pair, totals[name][build], strict=True):
                require(all(type(row.get(k)) is int and row[k] > 0 for k in sources), "invalid clock")
                for k in sources:
                    total[k] += row[k]
        inputs[f"{name}/{sample}"] = runs
    for name in missing:
        del totals[name]
    return inputs, totals, dict(inputs=len(grid) - len(inputs), problems=len(missing))


def leaders(runs, key):
    """All jointly fastest builds for each CPU. A tie cannot win by insertion order."""
    groups = []
    for index in range(len(worker.CPUS)):
        best = min(pair[index][key] for pair in runs.values())
        groups.append(sorted(b for b, pair in runs.items() if pair[index][key] == best))
    return groups


def selection(groups, target, *, readings=worker.READINGS):
    rows = {}
    for name, runs in groups.items():
        expected = leaders(runs, target)
        direct = [sorted(r[i][target] for r in runs.values()) for i in range(len(worker.CPUS))]
        clear = expected[0] == expected[1] and all(t[1] * 4 >= t[0] * 5 for t in direct)
        choices = {}
        for key in readings:
            winners = leaders(runs, key)
            # Treat all equally fast predictions as possible choices. Score
            # the slowest of these on its own CPU, then keep the worse core.
            loss = max(Fraction(runs[b][i][target], direct[i][0])
                       for i, candidates in enumerate(winners) for b in candidates)
            choices[key] = dict(winners=winners, tied=any(len(c) > 1 for c in winners),
                                numerator=loss.numerator, denominator=loss.denominator)
        rows[name] = dict(expected=expected, clear=clear, choices=choices)
    summary = {}
    for key in readings:
        factors = {name: Fraction(v["choices"][key]["numerator"], v["choices"][key]["denominator"])
                   for name, v in rows.items()}
        worst = max(sorted(factors), key=factors.get, default=None)
        summary[key] = dict(
            clear_correct=sum(v["clear"] and factors[name] == 1 for name, v in rows.items()),
            tied=sum(v["choices"][key]["tied"] for v in rows.values()),
            within={str(p): sum(f * 100 <= p for f in factors.values()) for p in (100, 105, 110, 125, 150, 200)},
            worst=worst, worst_factor=float(factors[worst]) if worst else None,
        )
    return dict(n=len(rows), clear=sum(v["clear"] for v in rows.values()), readings=summary, cases=rows)


def pairs(groups, target, *, readings=worker.READINGS):
    """Count the two comparisons of each type per input without doubling their orientation."""
    scores = {key: dict(n=0, agreed=0, clear=0,
                        readings={t: dict(ordered=0, clear=0, inverted=0) for t in readings})
              for key in TYPES}
    for runs in groups.values():
        for left, right in combinations(sorted(runs), 2):
            c1, m1 = left.split("-", 1)
            c2, m2 = right.split("-", 1)
            score = scores["methods" if c1 == c2 else "compilers" if m1 == m2 else "crossed"]
            score["n"] += 1
            rows = list(zip(runs[left], runs[right], strict=True))
            signs = {a[target] < b[target] for a, b in rows}
            if len(signs) != 1 or any(a[target] == b[target] for a, b in rows):
                continue
            score["agreed"] += 1
            if not signs.pop():
                rows = [(b, a) for a, b in rows]
            clear = all(a[target] * 5 <= b[target] * 4 for a, b in rows)
            score["clear"] += clear
            for key, reading in score["readings"].items():
                ordered = all(a[key] < b[key] for a, b in rows)
                reading["ordered"] += ordered
                reading["clear"] += clear and ordered
                reading["inverted"] += clear and all(a[key] > b[key] for a, b in rows)
    return scores


def score(campaign=phase_replay.ROTATION):
    panels, specs, observations = worker.campaign_inputs(campaign)
    _, _, clocks = growth.rows(panels, specs, observations)
    items, totals, censored = aligned(specs, clocks)
    return dict(authority="diagnostic_only", candidate=campaign.candidate, censored=censored,
                results={key: dict(inputs=selection(items, key), problems=selection(totals, key),
                                   comparisons=pairs(items, key)) for key in TARGETS})


def brief(result):
    print("Excluded incomplete groups", result["censored"])
    for name, reference in result["results"].items():
        for kind in ("inputs", "problems"):
            group = reference[kind]
            print(f"{name} {kind}  {group['n']} groups   {group['clear']} clear winners")
            print("reading  exact   1.05x   1.10x   1.25x   clear   ties   worst")
            for key, reading in group["readings"].items():
                columns = "".join(f"{reading['within'][k]:8}" for k in ("100", "105", "110", "125"))
                print(f"{key:<6}{columns}{reading['clear_correct']:8}{reading['tied']:7}   "
                      f"{reading['worst_factor']} {reading['worst']}")
        for kind, group in reference["comparisons"].items():
            print(f"{kind} clear of all {group['clear']}/{group['n']}",
                  *(f"{key} {reading['clear']}" for key, reading in group["readings"].items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", action="store_true")
    phase_replay.select_campaign(parser)
    parser.set_defaults(campaign=phase_replay.ROTATION)
    args = parser.parse_args()
    result = score(args.campaign)
    if args.brief:
        brief(result)
    else:
        print(json.dumps(result, indent=2, allow_nan=False))
