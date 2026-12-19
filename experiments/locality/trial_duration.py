"""Keep measured duration and the worker deadline on separate axes."""
from collections import defaultdict
from fractions import Fraction
from statistics import median

from . import device_metrics as metrics, device_votes as votes, trial_worker as worker
from collect import require

# Use the shorter of the two reference times. A lower endpoint of
# 128 ms therefore requires *both* later CPU means to reach 128 ms.
LOWER_MS = (0, 2, 8, 32, 128, 512)
PREDICTIONS = (("cpu0", "plus", "cpu0"), ("cpu2", "plus", "cpu2"),
               ("base", "base", "forward"), ("base_reverse", "base", "reverse"),
               ("plus", "plus", "forward"), ("plus_reverse", "plus", "reverse"))


def times(observed):
    groups = defaultdict(list)
    for (problem, label), pair in observed.items():
        require([r["cpu"] for r in pair] == list(worker.CPUS)
                and all(type(r[key]) is int and r[key] > 0
                        for key in (*worker.READINGS, "target_x2") for r in pair), "invalid CPU clock")
        ns2 = min(r["target_x2"] for r in pair)
        group = max(ms for ms in LOWER_MS if 2_000_000 * ms <= ns2)
        groups[group].append((f"{problem}/{label}", pair))
    result = {}
    for group, cases in sorted(groups.items()):
        rows = {}
        for name in worker.READINGS:
            signed, errors = [], {}
            for label, pair in cases:
                factors = [Fraction(2 * r[name], r["target_x2"]) for r in pair]
                signed.extend(factors)
                errors[label] = max(metrics.factor(v, 1) for v in factors)
            require(len(errors) == len(cases), "ambiguous case label")
            rows[name] = dict(metrics.spread(errors.values()), median_ratio=float(median(signed)),
                              worst_case=max(errors, key=errors.get))
        result[str(group)] = dict(n=len(cases), **rows)
    return result


def deadlines(cells, scores):
    """A limit can occur on both grids. Decide consistency within each case first."""
    result = {}
    for ms in sorted({edge for _, edge in cells}):
        later = [set(v["cpu0"][1:] + v["cpu2"][1:]) for (_, edge), v in cells.items() if edge == ms]
        same = sum(len(v) == 1 for v in later)
        row = dict(n=same, split=len(later) - same, timeouts=sum(v == {votes.TLE} for v in later))
        for source, score in scores.items():
            winners = votes.single_winners([r for r in score["winner_cases"] if r["limit_ms"] == ms])
            require("separated" not in row or row["separated"] == winners["n"], "different deadline pairs")
            row["separated"] = winners["n"]
            for name, arm, reading in PREDICTIONS:
                if arm != source:
                    continue
                held = score["by_limit"][str(ms)]["held_out"][reading]
                require(held["n"] == same, "different unanimous votes")
                row[name] = dict(held, winners=winners[reading]["correct"])
        result[str(ms)] = row
    return result


def sum_deadlines(groups):
    result = {}
    for ms in sorted({s for g in groups for s in g["by_limit"]}, key=int):
        items = [g["by_limit"][ms] for g in groups if ms in g["by_limit"]]
        row = {k: sum(v[k] for v in items) for k in ("n", "timeouts", "split", "separated")}
        for name, _, _ in PREDICTIONS:
            row[name] = {k: sum(v[name][k] for v in items) for k in items[0][name]}
        result[ms] = row
    return result


def brief(pooled):
    print("Duration in ms by lower endpoint on both CPUs. Time within 1.30x and median signed factor.")
    for ms, item in pooled["duration"].items():
        values = "   ".join(f"{name} {item[name]['within']['130']}/{item['n']} "
                            f"({item[name]['median_ratio']:.2f}x)" for name in worker.READINGS)
        print(f"  {ms:>4} ms   {values}")
    print("Actual unanimous decisions by deadline. First candidate reading on each CPU.")
    for ms, row in pooled["by_limit"].items():
        values = "   ".join(f"{name} missed {row[name]['missed_timeouts']} "
                            f"extra {row[name]['false_timeouts']} winners {row[name]['winners']}/{row['separated']}"
                            for name in ("plus", "plus_reverse"))
        print(f"  {ms:>4} ms   timeout {row['timeouts']}/{row['n']}   {values}")
