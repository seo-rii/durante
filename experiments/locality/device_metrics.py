"""Compare relative CPU costs without fitting a clock to the submitted programs."""
from collections import Counter
from fractions import Fraction
from itertools import product
from statistics import median

from . import default_model as model, device
from collect import require

DIRECTIONS = ("forward", "reverse")
BANDS = (110, 125, 130, 150, 200)
# Vary a single coordinate of (task, level, distribution, seed, program).
AXES = {"algorithms": 4, "growth": 1, "distribution": 2}


def spread(values):
    """Nearest-rank p95 and inclusive, exact factor thresholds."""
    ordered = sorted(values)
    n = len(ordered)
    require(n and ordered[0] >= 1, "missing or invalid discrepancy")
    return dict(n=n, median=float(median(ordered)), p95=float(ordered[(95 * n - 1) // 100]),
                worst=float(ordered[-1]), within={str(p): sum(v * 100 <= p for v in ordered) for p in BANDS})


def factor(a, b):
    return max(a, b) / min(a, b)


def sign(ratio):
    return int(ratio > 1) - int(ratio < 1)


def paired_wins(a, b):
    """Compare matched native-only rounds, leaving equal CPU times unassigned."""
    counts = Counter((x > y) - (x < y) for x, y in zip(a["references"], b["references"], strict=True))
    return counts[-1], counts[1]


def one(a, b):
    """All ratios are time of b divided by time of a, or work in the same direction."""
    x, y = a["references"], b["references"]
    require(len(x) == len(y) > 1, "missing held-out native reference")
    m, n = model.native.twice_median(x), model.native.twice_median(y)
    native = Fraction(n, m)
    durante = Fraction(b["estimates"][0], a["estimates"][0])
    work = Fraction(b["work"], a["work"])
    separated = int(max(x) < min(y)) - int(max(y) < min(x))
    result = dict(native=native, durante=durante, work=work, separated=separated,
                  first_native_ms=m / 2e6, second_native_ms=n / 2e6,
                  first_cpu=Fraction(y[0], x[0]),
                  later_cpu=Fraction(model.native.twice_median(y[1:]), model.native.twice_median(x[1:])))
    result.update(first_estimate_ns=a["estimates"][0], second_estimate_ns=b["estimates"][0])
    if "charges" in a or "charges" in b:
        require(a["charges"].keys() == b["charges"].keys(), "inconsistent price terms")
        # Delta is B minus A, in the same Milan units, before final ns rounding.
        result["contributions_ms"] = {k: (b["charges"][k] - x) / (model.TICKS * 1_000_000)
                                      for k, x in a["charges"].items() if b["charges"][k] != x}
    if a.get("paired") and b.get("paired"):
        result["first_wins"], result["second_wins"] = paired_wins(a, b)
    return result


def contrast(first, second):
    """Never pool clocks, samples or estimates across the two schedules."""
    a, b = (one(x, y) for x, y in zip(first, second, strict=True))
    stable = a["separated"] != 0 and a["separated"] == b["separated"]
    agree = sign(a["native"]) != 0 and sign(a["native"]) == sign(b["native"])
    gap = min(factor(run["native"], 1) for run in (a, b)) if agree else Fraction(1)
    return dict(first=first[0]["case"], second=second[0]["case"], problem=first[0]["spec"]["problem"],
                forward=a, reverse=b, stable=stable, agree=agree, gap=gap,
                disagreement=a["separated"] * b["separated"] < 0)


def order(rows, keys=("durante", "work")):
    """All rows in the denominator have a common, non-tied native order."""
    result = dict(n=len(rows))
    for key in keys:
        def score(row, direction):
            run = row[direction]
            return sign(run["native"]) * sign(run[key])

        votes = [(score(row, "forward"), score(row, "reverse")) for row in rows]
        result[key] = dict(forward=sum(x == 1 for x, _ in votes), reverse=sum(y == 1 for _, y in votes),
                           both=sum(min(v) == 1 for v in votes), tie=sum(0 in v for v in votes),
                           both_inverted=sum(max(v) == -1 for v in votes))
    return result


def regret(run, key):
    """Native cost of following the cheaper prediction. Charge ties the more expensive choice."""
    native = run["native"]
    return Fraction(1) if sign(native) * sign(run[key]) > 0 else factor(native, 1)


def slowdowns(rows, *, keys=("cpu", "durante")):
    """Classify A slower, B slower or neither at each fixed ratio.

    Use the later native medians on both cores to label each pair. Keep
    disagreements out of both denominators. Require both first readings
    to identify the same category for a hit, including the middle one.
    """
    results = {}
    for cutoff in (150, 200, 400):
        def category(ratio):
            return int(100 * ratio >= cutoff) - int(cutoff * ratio <= 100)

        evidence = []
        for r in rows:
            a, b = (category(r[d]["native"]) for d in DIRECTIONS)
            if a == b:
                evidence.append((r, a))
        far = sum(label != 0 for _, label in evidence)
        group = dict(slower=far, closer=len(evidence) - far, unresolved=len(rows) - len(evidence))
        for metric in keys:
            detected = close = opposite = 0
            for r, label in evidence:
                predictions = {category(r[d][metric]) for d in DIRECTIONS}
                if label:
                    detected += predictions == {label}
                    opposite += -label in predictions
                else:
                    close += predictions == {0}
            group[metric] = dict(detected=detected, opposite_on_either_core=opposite, closer=close)
        results[str(cutoff)] = group
    return results


def first_runs(contrasts, *, choices):
    """Compare first CPU trials and ordinary estimates against later native medians."""
    rows = [{d: dict(native=r[d]["later_cpu"], cpu=r[d]["first_cpu"], durante=r[d]["durante"])
             for d in DIRECTIONS} for r in contrasts]

    def winner(r):
        return sign(r["forward"]["native"]) * sign(r["reverse"]["native"])

    keys = ("cpu", "durante")
    agreed = [r for r in rows if winner(r) > 0]
    clear = [r for r in agreed if all(4 * factor(r[d]["native"], 1) >= 5 for d in DIRECTIONS)]
    result = dict(n=len(rows), disagree=sum(winner(r) < 0 for r in rows), tied=sum(winner(r) == 0 for r in rows),
                  agreed=order(agreed, keys), agreed_125=order(clear, keys))
    if choices:
        result["slowdowns"] = slowdowns(rows)
    for key in keys:
        result[key] = dict(worse_of_two=spread(max(factor(r[d]["native"], r[d][key]) for d in DIRECTIONS)
                                               for r in rows))
        if choices:
            result[key]["regret"] = spread(max(regret(r[d], key) for d in DIRECTIONS) for r in rows)
    return result


def predicted_gaps(rows, directions=DIRECTIONS):
    """Select by estimates alone. Score against the median on both native cores."""
    result = {}
    for cutoff in (110, 125, 150, 200):
        chosen = [r for r in rows
                  if all(100 * factor(r[d]["durante"], 1) >= cutoff for d in directions)
                  and len({sign(r[d]["durante"]) for d in directions}) == 1]
        result[str(cutoff)] = dict(n=len(chosen), correct=sum(
            all(sign(r[directions[0]]["durante"]) == sign(r[d]["native"]) for d in DIRECTIONS) for r in chosen))
    return result


def summary(rows, *, choices):
    stable = [r for r in rows if r["stable"]]
    result = dict(n=len(rows), disagree=sum(r["disagreement"] for r in rows), predicted_gaps=predicted_gaps(rows),
                  single_run_gaps={d: predicted_gaps(rows, (d,)) for d in DIRECTIONS},
                  unresolved=sum(not r["stable"] and not r["disagreement"] for r in rows),
                  medians=order([r for r in rows if r["agree"]]),
                  stable=order(stable), stable_125=order([r for r in stable if r["gap"] * 4 >= 5]),
                  stable_200=order([r for r in stable if r["gap"] >= 2]),
                  core_discrepancy=spread(factor(r["forward"]["native"], r["reverse"]["native"]) for r in rows))
    for key in ("durante", "work"):
        errors = {d: [factor(r[d]["native"], r[d][key]) for r in rows] for d in DIRECTIONS}
        result[key] = {d: spread(errors[d]) for d in DIRECTIONS}
        result[key]["worse_of_two"] = spread(max(pair) for pair in zip(*errors.values(), strict=True))
        if choices:
            result[key]["regret"] = {d: spread(regret(r[d], key) for r in rows) for d in DIRECTIONS}
    return result


def indexed(forward, reverse, panel=device.STANDARD):
    """Verify alignment before inferring anything about the measured solutions."""
    groups = {}
    for a, b in zip(forward, reverse, strict=True):
        s = a["spec"]
        require(model.exact_object(s, b["spec"]) and a["case"] == b["case"] == s["case"],
                "unmatched device inputs")
        key = s["problem"], s["level"], s["variant"], s["seed"], s["method"]
        require(key not in groups, "duplicate CPU case")
        groups[key] = a, b
    grid = product(panel.problems, range(4), range(2), panel.seeds, range(2))
    require(set(groups) == set(grid), "incomplete CPU comparison")
    return groups


def neighbors(groups, axis):
    for key, left in groups.items():
        if key[axis] == (3 if axis == AXES["growth"] else 1):
            continue
        next_key = (*key[:axis], key[axis] + 1, *key[axis+1:])
        right = groups[next_key]
        x, y = left[0]["spec"], right[0]["spec"]
        if axis == AXES["algorithms"]:
            require(x["input_sha256"] == y["input_sha256"] and x["expected_sha256"] == y["expected_sha256"]
                    and x["binary_sha256"] != y["binary_sha256"], "unmatched algorithm pair")
        else:
            require(x["binary_sha256"] == y["binary_sha256"] and x["input_sha256"] != y["input_sha256"],
                    "unmatched input pair")
        yield left, right


def switches(groups):
    """When the input distribution changes, should the winner change too?"""
    result = dict(n=0, stable=0, switches=0)
    keys = ("correct_switch", "correct_same", "inverted_switch", "false_switch", "missed_switch",
            "inverted_same", "tie")
    scores = {key: {d: Counter(dict.fromkeys(keys, 0)) for d in DIRECTIONS} for key in ("durante", "work")}
    for task, level, variant, seed, method in groups:
        if variant or method:
            continue
        result["n"] += 1
        controls = [contrast(groups[task, level, shape, seed, 0], groups[task, level, shape, seed, 1])
                    for shape in (0, 1)]
        if not all(c["stable"] for c in controls):
            continue
        result["stable"] += 1
        actual = [sign(c["forward"]["native"]) for c in controls]
        change = actual[0] != actual[1]
        result["switches"] += change
        for key, per_direction in scores.items():
            for direction, stats in per_direction.items():
                predicted = [sign(c[direction][key]) for c in controls]
                if 0 in predicted:
                    stats["tie"] += 1
                elif predicted == actual:
                    stats["correct_switch" if change else "correct_same"] += 1
                elif predicted[0] != predicted[1]:
                    stats["inverted_switch" if change else "false_switch"] += 1
                else:
                    stats["missed_switch" if change else "inverted_same"] += 1
    return dict(result, **scores)


def report(rows, *, choices):
    per_problem = {p: summary([r for r in rows if r["problem"] == p], choices=choices)
                   for p in sorted({r["problem"] for r in rows})}
    result = dict(all=summary(rows, choices=choices), by_problem=per_problem,
                  first_runs=first_runs(rows, choices=choices))
    # Conversion to floats is only for presentation. All decisions, medians
    # and cutoff checks above used the exact ratios.
    for row in rows:
        row["gap"] = float(row["gap"])
        for d in DIRECTIONS:
            for key in ("native", "durante", "work", "first_cpu", "later_cpu"):
                row[d][key] = float(row[d][key])
    result["details"] = rows
    return result


def compare(forward, reverse, panel=device.STANDARD):
    groups = indexed(forward, reverse, panel)
    result = {name: report([contrast(a, b) for a, b in neighbors(groups, axis)], choices=name == "algorithms")
              for name, axis in AXES.items()}
    result["algorithms"]["distribution_switches"] = switches(groups)
    return result


def compiler_pairs(gcc, clang):
    """Hold problem, source, algorithm, answer and stdin fixed across the two builds."""
    groups = [indexed(rows["forward"], rows["reverse"], panel)
              for rows, panel in ((gcc, device.LONG), (clang, device.CLANG))]
    for key, first in groups[0].items():
        second = groups[1][key]
        a, b = first[0]["spec"], second[0]["spec"]
        require(a.keys() == b.keys()
                and {k for k in a if a[k] != b[k]} == {"binary_sha256", "native", "ordinary"},
                "different inputs or reused compiler builds")
        yield first, second


def compilers(gcc, clang):
    rows = []
    for first, second in compiler_pairs(gcc, clang):
        row = contrast(first, second)
        row.update(first="gcc/" + row["first"], second="clang/" + row["second"])
        rows.append(row)
    return report(rows, choices=True)
