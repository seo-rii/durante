"""Compare the range of four worker readings with four readings from each meter."""
from collect import require

CLOCKS = ("worker", "base", "plus")


def bounds(panels, finished, *, arms=("base", "plus")):
    """Both later votes at the longest deadline and both estimates on each CPU."""
    rows = {}
    for (problem, label), native in finished.items():
        require(len(native) == 2 and all(len(run) == 3 for run in native), "missing native repetition")
        samples = {"worker": [ns for run in native for ns in run[1:]]}
        for arm in arms:
            pair = panels[problem]["arms"][arm]["timings"][label]
            require(len(pair) == 2 and all(len(row["estimates"]) == 2 and row["case"] == label and
                                          row["spec"]["problem"] == problem for row in pair),
                    "different measured repetitions")
            samples[arm] = [ns for row in pair for ns in row["estimates"]]
        require(all(type(n) is int and n > 0 for row in samples.values() for n in row),
                "invalid repeated time")
        rows[problem, label] = {k: (min(v), max(v)) for k, v in samples.items()}
    return rows


def limit_changes(spans):
    """Count all positive integer millisecond limits where two readings disagree."""
    ms = 1_000_000
    result = dict(cases=0, affected=0, case_limits=0, either_1pct=0, either_5pct=0,
                  both_1pct=0, both_5pct=0)
    for low, high in spans:
        require(type(low) is int and type(high) is int and 0 < low <= high, "invalid time range")
        result["cases"] += 1
        # The exact ceiling rule passes at the deadline. Split limits
        # therefore satisfy low <= limit * ms < high, even for uint64 times.
        first, last = (low + ms - 1) // ms, (high - 1) // ms
        if first > last:
            continue
        result["affected"] += 1
        result["case_limits"] += last - first + 1
        for pct in (1, 5):
            # First limit with enough time to spare, last with a large
            # enough overrun. Require the same limit for a two-sided gap.
            unit = (100 - pct) * ms
            early = (100 * low + unit - 1) // unit
            late = 100 * high // ((100 + pct) * ms)
            result[f"either_{pct}pct"] += early <= last or late >= first
            result[f"both_{pct}pct"] += early <= late
    return result


def deadlines(rows, clocks):
    return {clock: limit_changes(row[clock] for row in rows.values()) for clock in clocks}


def order(a, b):
    """The two ranges must be strictly disjoint, even for different run choices."""
    return 1 if a[1] < b[0] else -1 if b[1] < a[0] else 0


def summarize(specs, rows):
    clocks = {}
    for clock in CLOCKS:
        spans = [row[clock] for row in rows.values()]
        clocks[clock] = dict(cases=len(spans), identical=sum(a == b for a, b in spans),
                             within_1pct=sum(100 * b <= 101 * a for a, b in spans),
                             within_5pct=sum(100 * b <= 105 * a for a, b in spans),
                             pairs=0, disjoint=0, matched=0, reversed=0, clear=0, matched_clear=0)

    # Registration pairs methods with the same compiler and input.
    # A completed side still contributes to the time ranges when
    # its partner failed to finish at the highest deadline.
    keys = [(s["problem"], s["label"]) for s in specs]
    require(len(keys) % 2 == 0 and len(set(keys)) == len(keys) and rows.keys() <= set(keys),
            "different registered method pairs")
    for left, right in zip(keys[::2], keys[1::2], strict=True):
        if left not in rows or right not in rows:
            continue
        a, b = rows[left], rows[right]
        target = order(a["worker"], b["worker"])
        fast, slow = (a, b) if target == 1 else (b, a)
        clear = 5 * fast["worker"][1] <= 4 * slow["worker"][0]
        for name, counts in clocks.items():
            choice = order(a[name], b[name])
            counts["pairs"] += 1
            counts["disjoint"] += bool(choice)
            counts["matched"] += choice * target == 1
            counts["reversed"] += choice * target == -1
            counts["clear"] += clear
            counts["matched_clear"] += clear and choice == target
    return clocks
