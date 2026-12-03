"""Verify and score one fixed cache-and-branch event price against native CPU references."""

import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from memory_cost_capacity import minimize, normalized_rows, verify


FIELDS = ("Ir", "D1mr+D1mw", "DLmr+DLmw", "Bcm+Bim", "launch")
VOLUME_FIELDS = ("Ir", "Bc+Bi", "Dr", "Dw", "launch")
EVENTS = ("Ir", "D1mr", "D1mw", "DLmr", "DLmw", "Bcm", "Bim", "Bc", "Bi", "Dr", "Dw")
COHORTS = {"pilot": 12, "mixed": 40, "short": 40}
REFERENCE_SHA256 = "a3dc9170ef3792e62f0bd18fdc57f81d78f0054e725edf63cc1351fdf77ea368"


def features(events):
    if any(type(events.get(k)) is not int or events[k] < 0 for k in EVENTS) or events["Ir"] == 0:
        raise ValueError("missing or invalid required event count")
    return (events["Ir"], events["D1mr"] + events["D1mw"], events["DLmr"] + events["DLmw"],
            events["Bcm"] + events["Bim"], 1)


def observations(refs, receipts):
    if set(refs) != set(receipts):
        raise ValueError("census does not match registration")
    rows = {}
    for name, ref in sorted(refs.items()):
        rec = receipts[name]
        if rec["request_sha256"] != ref["request_sha256"]:
            raise ValueError(f"{name}: wrong request hash")
        if rec["stdin_sha256"] != ref["input_sha256"] or rec["artifact_sha256"] != ref["artifact_digests"]["Main"]:
            raise ValueError(f"{name}: input or executable differs from registered bytes")
        times = ref["ordinary_ns"]
        if len(times) != 7 or any(type(t) is not int or t <= 0 for t in times):
            raise ValueError(f"{name}: invalid ordinary reference")
        status = rec["status"]
        if status not in {"complete", "timeout", "unavailable", "incorrect"}:
            raise ValueError(f"{name}: invalid status")
        target = median(times)
        row = rows[name] = dict(family=ref["problem"], cohort=name.split("/")[0], status=status,
                                 ordinary_ns=target, features=None)
        if status == "complete":
            if rec["stdout_sha256"] != ref["expected_sha256"]:
                raise ValueError(f"{name}: stdout mismatch on complete receipt")
            row["features"] = features(rec["events"])
            events = rec["events"]
            row["volumes"] = (events["Ir"], events["Bc"] + events["Bi"], events["Dr"], events["Dw"], 1)
            for key in ("tool_cpu_ns", "tool_wall_ns"):
                value = rec[key]
                if type(value) is not int or value <= 0:
                    raise ValueError(f"{name}: invalid duration")
                row[key] = value
    return rows


def compare(rows, train, test, previous=None, *, require_complete=True, feature="features"):
    qualified = [n for n in train if rows[n]["features"] is not None]
    result = dict(training=list(train), missing_training=sorted(set(train) - set(qualified)), cases={},
                  count=len(test), passed=0)
    weights = None
    if qualified and (len(qualified) == len(train) or not require_complete):
        samples = [(rows[n][feature], rows[n]["ordinary_ns"], rows[n]["ordinary_ns"]) for n in qualified]
        proof = previous["certificate"] if previous is not None else minimize(samples)["certificate"]
        lower, upper = verify(*normalized_rows(samples), proof)
        if upper - lower > Fraction(1, 10**9):
            raise ValueError("uncertified minimax optimum")
        weights = [Fraction(w) for w in proof["primal_ns_per_unit"]]
        result.update(certificate=proof, error_interval=[lower.as_integer_ratio(), upper.as_integer_ratio()])
    for name in test:
        row = rows[name]
        entry = result["cases"][name] = dict(status=row["status"], within_30=False)
        if row["features"] is not None and weights is not None:
            estimate = sum(x*w for x, w in zip(row[feature], weights, strict=True))
            error = estimate / row["ordinary_ns"] - 1
            entry.update(estimate_ns=estimate.as_integer_ratio(), error_pct=float(100*error),
                         within_30=abs(error) <= Fraction(3, 10))
            result["passed"] += entry["within_30"]
    return result


def score(refs, receipts, prior=None):
    rows = observations(refs, receipts)
    if Counter(r["cohort"] for r in rows.values()) != COHORTS:
        raise ValueError("expected all 92 native inputs in the three registered cohorts")
    all_names = sorted(rows)
    pilot = [n for n in all_names if rows[n]["cohort"] == "pilot"]
    families = sorted({r["family"] for r in rows.values()})
    primary = compare(rows, pilot, all_names, prior["primary"] if prior else None)
    volumes = compare(rows, pilot, all_names, prior["work_volume"] if prior else None, feature="volumes")
    def by_cohort(fit):
        passes = Counter(rows[name]["cohort"] for name, case in fit["cases"].items() if case["within_30"])
        return {name: dict(passed=passes[name], count=count) for name, count in COHORTS.items()}
    cohort_scores = by_cohort(primary)
    family_results = {}
    for family in families:
        test = [n for n in all_names if rows[n]["family"] == family]
        train = [n for n in all_names if rows[n]["family"] != family]
        family_results[family] = compare(rows, train, test, prior["family_holdout"][family] if prior else None,
                                         require_complete=False)
    complete = [r for r in rows.values() if r["features"] is not None]
    overhead = {}
    for field in ("tool_cpu_ns", "tool_wall_ns"):
        ratios = [Fraction(r[field], r["ordinary_ns"]) for r in complete]
        if ratios:
            overhead[field] = dict(median_over_reference=float(median(ratios)), max_over_reference=float(max(ratios)))
    return dict(fields=FIELDS, primary=primary, by_cohort=cohort_scores,
                work_volume_fields=VOLUME_FIELDS, work_volume=volumes, work_volume_by_cohort=by_cohort(volumes),
                passes_heldout_80=all(cohort_scores[k]["passed"]==40 for k in ("mixed","short")),
                family_holdout=family_results, family_holdout_passed=sum(v["passed"] for v in family_results.values()),
                statuses=dict(Counter(r["status"] for r in rows.values())), overhead=overhead)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("receipts", type=Path, help="validated collector records keyed by full case ID")
    ap.add_argument("--references", type=Path, default=HERE.parent / "contest_long_native/counter_transfer/references.json")
    ap.add_argument("--proofs", type=Path, help="replay the published price certificates using exact arithmetic")
    args = ap.parse_args()
    reference_bytes = args.references.read_bytes()
    if sha256(reference_bytes).hexdigest() != REFERENCE_SHA256:
        raise SystemExit("registered reference hash mismatch")
    print(json.dumps(score(json.loads(reference_bytes), json.loads(args.receipts.read_bytes()),
                           json.loads(args.proofs.read_bytes()) if args.proofs else None), indent=2, sort_keys=True,
                     allow_nan=False))
