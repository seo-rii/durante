"""Certify a single price on Cloud CPU and program work, with entire-problem holdouts."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from memory_cost_capacity import minimize, normalized_rows, verify

FEATURES = ("instructions", "latency_x16", "memory_bytes", "startup_estimate_ns", "launch")
LIMIT = Fraction(3, 10)


def read(name):
    return json.loads((HERE / name).read_bytes())


def fit_and_score(rows, training, testing, previous=None):
    eligible = [k for k in training if rows[k][0] is not None]
    if not eligible:
        raise ValueError("no complete measurements in training set")
    training_data = [(rows[k][0], rows[k][1], rows[k][1]) for k in eligible]
    if previous is None:
        options = {"dual_feasibility_tolerance": 1e-10, "primal_feasibility_tolerance": 1e-10}
        proof = minimize(training_data, solver_options=options)["certificate"]
    else:
        proof = previous["certificate"]
    lower, upper = verify(*normalized_rows(training_data), proof)
    if upper - lower > Fraction(1, 10**9):
        raise ValueError("uncertified minimax fit")
    prices = [Fraction(value) for value in proof["primal_ns_per_unit"]]
    signed = {}
    for key in testing:
        values, reference = rows[key]
        if values is not None:
            estimate = sum(x * price for x, price in zip(values, prices, strict=True))
            signed[key] = estimate / reference - 1
    worst = max(signed, key=lambda key: abs(signed[key]), default=None)
    return dict(training_enrolled=len(training), training_complete=len(eligible),
                training_error_interval_pct=[float(100*lower), float(100*upper)], certificate=proof,
                test_enrolled=len(testing), test_complete=len(signed),
                test_passed=sum(abs(e) <= LIMIT for e in signed.values()), test_worst=worst,
                test_signed_pct={k: float(100*e) for k, e in signed.items()})


def report(proofs):
    refs = read("references.json")
    startup = read("startup_prices.json")
    trials = read("results.json")["trials"]
    assert set(trials) == set(refs) == set(startup) and len(refs) == 92
    rows = {}
    for key, ref in refs.items():
        c = trials[key]["counters"]
        values = None if c is None else [*(c[f] for f in FEATURES[:3]), Fraction(*startup[key]), 1]
        rows[key] = (values, median(ref["ordinary_ns"]))
    keys = sorted(refs)
    families = sorted({r["problem"] for r in refs.values()})
    assert len(families) == 12
    folds = {}
    for fold in ["all", *families]:
        train = [k for k in keys if fold == "all" or refs[k]["problem"] != fold]
        test = [k for k in keys if fold == "all" or refs[k]["problem"] == fold]
        folds[fold] = fit_and_score(rows, train, test, None if proofs is None else proofs[fold])
    transferred = [folds[f] for f in families]
    return dict(features=FEATURES, folds=folds, held_out_enrolled=sum(f["test_enrolled"] for f in transferred),
                held_out_complete=sum(f["test_complete"] for f in transferred),
                held_out_passed=sum(f["test_passed"] for f in transferred))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit", action="store_true", help="generate the certificates with SciPy HiGHS")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(report(None if args.fit else read("joint_results.json")["folds"]), indent=2, sort_keys=True))
