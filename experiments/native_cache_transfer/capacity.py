"""Retrospective all-case minimax capacity; coefficients from this check are diagnostic only."""

import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from score import COHORTS, FIELDS, HERE, REFERENCE_SHA256, VOLUME_FIELDS, compare, observations


def capacity(refs, receipts, proofs=None):
    rows = observations(refs, receipts)
    if Counter(r["cohort"] for r in rows.values()) != COHORTS:
        raise ValueError("expected all registered cases")
    cases = sorted(rows)
    result = dict(scope="retrospective all-case fit", denominator=len(rows),
                  qualified=sum(v["features"] is not None for v in rows.values()), models={})
    for name, feature, fields in (("simulated", "features", FIELDS), ("volumes", "volumes", VOLUME_FIELDS)):
        previous = proofs["models"][name] if proofs else None
        scores = compare(rows, cases, cases, previous, require_complete=False, feature=feature)
        info = dict(fields=fields, passed=scores["passed"], missing=scores["missing_training"])
        if "certificate" in scores:
            info["certificate"] = scores["certificate"]
            info["optimum_error_interval"] = scores["error_interval"]
            info["optimum_error_pct_interval"] = [float(100*Fraction(*edge)) for edge in scores["error_interval"]]
            worst = max((abs(Fraction(*row["estimate_ns"]) / rows[k]["ordinary_ns"] - 1), k)
                        for k,row in scores["cases"].items() if "estimate_ns" in row)
            info["worst_case"] = worst[1]
        result["models"][name] = info
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("receipts", type=Path)
    p.add_argument("--references", type=Path, default=HERE.parent / "contest_long_native/counter_transfer/references.json")
    p.add_argument("--proofs", type=Path)
    a = p.parse_args()
    ref = a.references.read_bytes()
    if sha256(ref).hexdigest() != REFERENCE_SHA256:
        raise SystemExit("reference digest differs")
    print(json.dumps(capacity(json.loads(ref), json.loads(a.receipts.read_bytes()),
                              json.loads(a.proofs.read_bytes()) if a.proofs else None), indent=2, sort_keys=True,
                     allow_nan=False))
