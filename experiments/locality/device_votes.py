"""Compare actual worker decisions on two CPUs with one ordinary run at common deadlines."""
from collections import Counter, defaultdict
from fractions import Fraction
import json

from . import device, device_limits as limits, device_replay, monotone_bounds
from collect import require

AC, TLE = limits.AC, limits.TLE


def tally(pairs):
    """Actual and predicted status, with the two error directions kept separate."""
    return dict(n=len(pairs), correct=sum(a == b for a, b in pairs),
                missed_timeouts=sum(a == TLE and b == AC for a, b in pairs),
                false_timeouts=sum(a == AC and b == TLE for a, b in pairs))


def compare(rows, *, passes=3):
    """One comparison per executable, input and deadline. Preserve trial order."""
    require(rows, "no decisions")
    require(type(passes) is int and passes in (2, 3), "unexpected meter repetitions")
    for r in rows:
        for name, n in (("cpu2", 3), ("cpu0", 3), ("predictions", 2 * passes)):
            votes = r.get(name)
            require(isinstance(votes, list) and len(votes) == n and all(v in (AC, TLE) for v in votes),
                    "invalid deadline votes")
    steady = [r for r in rows if len(set(r["cpu2"])) == len(set(r["cpu0"])) == 1]
    consensus = [r for r in steady if r["cpu2"][0] == r["cpu0"][0]]
    held = [r for r in rows if len(set(r["cpu2"][1:] + r["cpu0"][1:])) == 1]
    counts = dict(n=len(rows), cpu2_split=sum(len(set(r["cpu2"])) > 1 for r in rows),
                  cpu0_split=sum(len(set(r["cpu0"])) > 1 for r in rows), both_unanimous=len(steady),
                  conflict=len(steady) - len(consensus), consensus=len(consensus),
                  prediction_flips=sum(len(set(r["predictions"])) > 1 for r in rows))
    counts["held_out"] = {cpu: tally([(r["cpu2"][1], r[cpu][0]) for r in held]) for cpu in ("cpu2", "cpu0")}
    for name, index in (("forward", 0), ("reverse", passes)):
        first = dict(all_agree=0, cpu2_only=0, cpu0_only=0, device_only=0)
        for row in rows:
            a, b, d = row["cpu2"][0], row["cpu0"][0], row["predictions"][index]
            if a == b:
                first["all_agree" if d == a else "device_only"] += 1
            else:
                first["cpu2_only" if d == b else "cpu0_only"] += 1
        counts[name] = dict(first=first, consensus=tally([(r["cpu2"][0], r["predictions"][index])
                                                        for r in consensus]))
        counts["held_out"][name] = tally([(r["cpu2"][1], r["predictions"][index]) for r in held])
    return counts


def boundaries(cells, *, passes=3, deadlines=limits.LIMITS):
    """Score both sides of the observed transition once per executable and input.

    Find the highest unanimous timeout and the lowest unanimous finish using
    only the last two votes on each CPU. Keep either first vote out of selection.
    Among one-sided cases, record timeouts at the largest registered
    deadline and finishes at the smallest only when all four votes agree.
    """
    require(type(passes) is int and passes in (2, 3), "unexpected meter repetitions")
    targets = defaultdict(dict)
    for (i, ms), cell in cells.items():
        votes = set(cell["cpu2"][1:] + cell["cpu0"][1:])
        bounds = targets[i]
        if len(votes) == 1:
            status, = votes
            choose = max if status == TLE else min
            bounds[status] = choose(ms, bounds.get(status, ms))
    result = dict(inputs=len(targets), bracketed=0, crossed=0, one_sided=0, neither=0,
                  timeout_only=0, finish_only=0, timeout_at_max=0, finish_at_min=0)
    readings = {arm: Counter(both=0, missed_timeouts=0, false_timeouts=0, both_wrong=0)
                for arm in ("cpu2", "cpu0", "forward", "reverse")}
    for i, pair in targets.items():
        if len(pair) < 2:
            result["one_sided" if pair else "neither"] += 1
            if TLE in pair:
                result["timeout_only"] += 1
                result["timeout_at_max"] += pair[TLE] == max(deadlines)
            elif AC in pair:
                result["finish_only"] += 1
                result["finish_at_min"] += pair[AC] == min(deadlines)
            continue
        if pair[TLE] >= pair[AC]:
            result["crossed"] += 1
            continue
        result["bracketed"] += 1
        for arm, counts in readings.items():
            field, index = (arm, 0) if arm in ("cpu0", "cpu2") else ("predictions", passes if arm == "reverse" else 0)
            missed = cells[i, pair[TLE]][field][index] == AC
            false = cells[i, pair[AC]][field][index] == TLE
            counts["both"] += not (missed or false)
            counts["missed_timeouts"] += missed
            counts["false_timeouts"] += false
            counts["both_wrong"] += missed and false
    return dict(result, held_out=readings)


def holdout_pairs(specs, cells, schedules, *, deadlines=limits.LIMITS):
    """Keep the first votes out of selection even when comparing the two solvers."""
    rows = []
    for i in range(0, len(specs), 2):
        a, b = specs[i:i+2]
        require(a["input_sha256"] == b["input_sha256"] and a["method"] != b["method"],
                "different paired input")
        for ms in deadlines:
            def later(index):
                c = cells[index, ms]
                return set(c["cpu2"][1:] + c["cpu0"][1:])

            x, y = later(i), later(i+1)
            if len(x) != 1 or len(y) != 1 or x == y:
                continue
            order = (i, i+1) if AC in x else (i+1, i)
            row = dict(limit_ms=ms, cases=[specs[k]["case"] for k in order])
            for cpu in ("cpu2", "cpu0"):
                row[cpu] = [cells[k, ms][cpu][0] for k in order]
            for d in ("forward", "reverse"):
                row[d] = [schedules[d][k]["estimates"][0] for k in order]
                row[d + "_work"] = [schedules[d][k]["work"] for k in order]
            rows.append(row)
    return rows


def scale_ceiling(rows, key):
    """Maximum sole winners reproduced by *one* clock rate, without selecting a rate."""
    events = Counter()
    ordered = 0
    for row in rows:
        fast, slow = row[key]
        if fast < slow:
            ordered += 1
            # A tie at the limit still finishes. A correct separation
            # requires limit / slow < multiplier <= limit / fast.
            ns = row["limit_ms"] * 1_000_000
            events[Fraction(ns, slow)] += 1
            events[Fraction(ns, fast)] -= 1
    current = best = 0
    # At a shared endpoint expired and new intervals must never count
    # simultaneously. Count the region just to the right of each endpoint.
    for edge in sorted(events):
        current += events[edge]
        best = max(best, current)
    monotone = monotone_bounds.sole_winners((*row[key], row["limit_ms"]) for row in rows)
    require(best <= monotone <= ordered, "invalid clock bound")
    return dict(ordered=ordered, maximum=best, monotone=monotone)


def single_winners(rows):
    # Count each (build, input) only once in the stricter summary.
    # The same input may separate its two solutions at several deadlines.
    identities = [(r.get("panel"), tuple(sorted(r["cases"]))) for r in rows]
    pairs = Counter(identities)
    result = dict(n=len(rows), distinct_pairs=len(pairs), repeated_pairs=sum(n > 1 for n in pairs.values()))
    for name in ("cpu2", "cpu0", "forward", "reverse"):
        counts = Counter(correct=0, inverted=0, both_pass=0, both_timeout=0)
        missed_pairs = set()
        for row, key in zip(rows, identities, strict=True):
            pair = row[name]
            if name in ("forward", "reverse"):
                pair = [TLE if ns > row["limit_ms"] * 1_000_000 else AC for ns in pair]
            status = limits.pair_result(*pair)
            counts[status] += 1
            if status != "correct":
                missed_pairs.add(key)
        result[name] = dict(counts, all_limits_correct=len(pairs) - len(missed_pairs))
    result["scale_ceiling"] = {key: scale_ceiling(rows, key)
                               for key in ("forward", "reverse", "forward_work", "reverse_work")}
    return result


def jointly(primary, peer, schedules, panel=device.STANDARD):
    """Bind both acquisitions to the same requests and require distinct response streams."""
    cells = defaultdict(dict)
    seen = set()
    for data, cpu in ((primary, 2), (peer, 0)):
        require(data["meta"]["cpu"] == cpu, "different voting CPU")
        # limits.score has already verified both complete acquisition schedules.
        for group in data["rows"]:
            for t in group["trials"]:
                receipt = t["receipt"]
                sha = receipt["sse_sha256"]
                require(sha not in seen, "reused deadline response")
                seen.add(sha)
                cell = cells[t["index"], t["limit_ms"]]
                cell.setdefault("cpu" + str(cpu), []).append(receipt["result"]["status"])

    specs = device.registered(panel)
    native = {}
    for (i, ms), cell in cells.items():
        estimates = []
        for d in ("forward", "reverse"):
            row = schedules[d][i]
            estimates.extend(row["estimates"])
        cell["predictions"] = [TLE if ns > ms * 1_000_000 else AC for ns in estimates]
        native[i, ms] = Counter(cell["cpu2"] + cell["cpu0"])

    result = compare(list(cells.values()))
    result["boundaries"] = boundaries(cells)
    result["winner_cases"] = holdout_pairs(specs, cells, schedules)
    result["winners"] = single_winners(result["winner_cases"])
    result["passes"] = {s["case"]: {str(ms): {cpu: cells[i, ms][cpu].count(AC) for cpu in ("cpu2", "cpu0")}
                                     for ms in limits.LIMITS} for i, s in enumerate(specs)}
    result["by_limit"] = {str(ms): compare([c for (_, limit), c in cells.items() if limit == ms])
                          for ms in limits.LIMITS}
    for direction in ("forward", "reverse"):
        times = [r["estimates"][0] for r in schedules[direction]]
        oracle = limits.score_times(specs, native, times)
        require(all(oracle["all"]["unanimous"][k] == n for k, n in result[direction]["consensus"].items()),
                "different consensus")
        result[direction].update(paired_limits=oracle["paired_limits"], suite=oracle["suite"],
                                 best_scale_in_hindsight=oracle["best_scale_in_hindsight"])
    return result


def registered_score(schedules=None, *, panel=device.STANDARD):
    if schedules is None:
        schedules, _ = device_replay.results(panel)
    primary, peer = (limits.read(panel, cpu) for cpu in (2, 0))
    cpu2, cpu0 = (limits.score(data, schedules, panel=panel) for data in (primary, peer))
    return dict(cpu2=cpu2, cpu0=cpu0, launches=cpu2["launches"] + cpu0["launches"],
                joint=jointly(primary, peer, schedules, panel))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    device.select_panel(parser)
    print(json.dumps(registered_score(panel=parser.parse_args().panel), indent=2, allow_nan=False))
