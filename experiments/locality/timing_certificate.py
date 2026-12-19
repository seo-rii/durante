"""Integer bounds on the errors of any common nonnegative v15 price table.

The file of signed multiplicities comes from a retrospective search. Replay
checks the inequalities directly with integers and never fits a coefficient.
"""
from collections import Counter
import json

from . import default_model as model, reference_screen
from collect import require, uint


PANEL = "ed06fb022a55ade746da754dd1a1930e2b8d08cee92a7c9bd2db0ddb56f7a56d"
WITNESSES = model.HERE / "timing_witnesses.json"
KEYS = (*model.KEYS, *model.native.REP_LOCALITY)


def bounds(samples, error_pct, any_reading):
    """Necessary bounds for the charge *before* the final ceil to nanoseconds."""
    low, _, _, middle, _, _, high = sorted(samples)
    if not any_reading:
        low = high = middle
    # If ceil(charge) >= k then charge > k - 1. The upper bound is inclusive.
    return ((100 - error_pct) * low + 99) // 100 - 1, (100 + error_pct) * high // 100


def contradictions(records, proofs, error_pct, any_reading):
    # Every group needs at least one error. When several groups use
    # the same input, a single missed input can account for at most
    # the total number of copies of groups containing that input.
    loads = Counter()
    result = []
    total = 0
    for proof in proofs:
        require(isinstance(proof, dict) and set(proof) == {"copies", "terms"}, "invalid timing witness")
        copies, group = proof["copies"], proof["terms"]
        require(type(copies) is int and copies > 0, "invalid number of witness copies")
        require(isinstance(group, dict) and group and group.keys() <= records.keys(),
                "empty or missing timing witness")
        total += copies
        balance = [0] * len(KEYS)
        lower = upper = 0
        for case, weight in group.items():
            require(type(weight) is int and weight != 0, "invalid timing multiplicity")
            loads[case] += copies
            samples, units = records[case]
            for i, count in enumerate(units):
                balance[i] += count * weight
            lo, hi = bounds(samples, error_pct, any_reading)
            if weight > 0:
                lower += weight * lo
            else:
                upper -= weight * hi
        # A nonnegative price vector cannot make the positive side cost
        # more. Yet meeting all tolerances requires it to cost strictly more.
        require(all(value <= 0 for value in balance), "timing witness does not dominate every term")
        require(lower >= upper > 0, "timing intervals do not prove a contradiction")
        result.append(dict(cases=list(group), copies=copies, above_ns=lower, at_most_ns=upper))
    require(loads, "no timing witnesses")
    most = max(loads.values())
    return dict(forced_misses=-(-total // most), copies=total, max_overlap=most, witnesses=result)


def misses_at_30(records, rates, any_reading):
    """Verify attainability in hindsight. These rates never enter prediction."""
    require(isinstance(rates, list) and len(rates) == len(KEYS)
            and all(type(value) is int and value >= 0 for value in rates), "invalid timing example")
    missed = []
    for case, (samples, units) in records.items():
        lower, upper = bounds(samples, 30, any_reading)
        charge = sum(rate * count for rate, count in zip(rates, units, strict=True))
        if not lower * model.TICKS < charge <= upper * model.TICKS:
            missed.append(case)
    return missed


def verify(rows):
    """Use only completed Milan runs from the three disjoint registrations."""
    require(len(rows) == len({(r["binary_sha256"], r["input_sha256"]) for r in rows}) ==
            len({r["case"] for r in rows}) == 1135, "wrong Milan timing cohort")
    selected = []
    records = {}
    for row in rows:
        samples = row["gce_samples_ns"]
        require(row.get("reference", "aonohako_wait_rusage") == "aonohako_wait_rusage"
                and len(samples) == 7 and all(uint(t, "CPU time") > 0 for t in samples),
                "different measurement boundary or samples")
        if not all(reference_screen.native_gates(samples)[1:]):
            continue
        work = model.features(row)
        units = tuple(model.priced_units(work, k) for k in KEYS)
        require(units[0] == 1 and all(type(v) is int and v >= 0 for v in units), "invalid timing units")
        selected.append([row["case"], row["binary_sha256"], row["input_sha256"], samples, units])
        records[row["case"]] = samples, units
    require(len(records) == 298 and model.fingerprint(selected) == PANEL, "different stable timing panel")
    data = json.loads(WITNESSES.read_bytes(), object_pairs_hook=model.unique)
    result = dict(n=len(records), features=len(KEYS))
    for label in ("median", "any_reading"):
        relaxed = label == "any_reading"
        target = data[label]
        missed = misses_at_30(records, target["example_30_ticks"], relaxed)
        if target["30"] == [] and not missed:
            # A verified price vector fits every input. No contradiction
            # is possible and the trivial lower bound of zero is tight.
            exact = dict(forced_misses=0, copies=0, max_overlap=0, witnesses=[])
        else:
            exact = contradictions(records, target["30"], 30, relaxed)
        result[label] = {"20": contradictions(records, target["20"], 20, relaxed), "30": exact}
        require(len(missed) == exact["forced_misses"], "timing example does not attain the bound")
        exact["minimum_misses"] = len(missed)
        exact["example_misses"] = missed
    return result
