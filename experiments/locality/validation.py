"""Apply the same frozen prices to untouched registrations and real verdicts."""
from collections import Counter
import json
from statistics import median

from . import default_model as model, independent

INPUTS = model.HERE / "independent105.jsonl"
LIMITS = model.HERE / "limits6.jsonl"


def candidates():
    """Compare the frozen diagnostic estimate with a fit on exact work alone."""
    frozen = model.read_model()
    engine, train = model.training()
    model.require(model.calibrate(engine, train) == frozen, "calibration drift")
    base = model.fit(train, model.WORK, anchors=model.calibration_walks(engine))
    return {"work": base, "ordinary": frozen}


def times(rows, prices):
    work = list(map(model.features, rows))
    return {label: [model.estimate_ns(d, candidate) for d in work] for label, candidate in prices.items()}


def band_coverage(rows, estimates, frozen):
    bands = (model.development_band(ns, frozen) for ns in estimates)
    covered = sum(2 * lo <= model.native.twice_median(r["gce_samples_ns"]) <= 2 * hi
                  for r, (lo, hi) in zip(rows, bands, strict=True))
    return dict(n=len(rows), covered=covered)


def compare(rows, prices):
    # The two studies have different timing methods and repetition counts.
    # Keep them separate even for language and duration slices.
    result = {}
    for reference in sorted({r["reference"] for r in rows}):
        cases = [r for r in rows if r["reference"] == reference]
        predictions = times(cases, prices)
        scored = model.evaluate(cases, predictions)
        maxima = prices["ordinary"]["training"]["maxima"]
        scored["development_p95_band"] = band_coverage(cases, predictions["ordinary"], prices["ordinary"])
        scored["readings_per_case"] = len(cases[0]["gce_samples_ns"])
        scored["counters_above_training_max"] = dict(Counter(
            k for work in map(model.features, cases) for k in maxima if model.priced_units(work, k) > maxima[k]))
        scored["bounds"] = model.bounds(cases)
        scored["largest_absolute_errors_ms"] = sorted(
            [{"case": r["case"], "reference": median(r["gce_samples_ns"]) / 1e6,
              "predicted": ns / 1e6} for r, ns in zip(cases, predictions["ordinary"], strict=True)],
            key=lambda v: abs(v["reference"] - v["predicted"]), reverse=True)[:5]
        result[reference] = scored
    return result


def verdicts(rows, prices):
    # Predict from one complete observation for both deadlines. Native
    # reference executions that timed out need no imputed completion time.
    result = {}
    for name, estimates in times(rows, prices).items():
        errors, unanimous, other, cells = [], [], Counter(), []
        outcomes = Counter()
        warnings = {"straddles": [], "one_side": []}
        for row, estimate in zip(rows, estimates, strict=True):
            if name == "ordinary":
                low, high = model.development_band(estimate, prices[name])
            for test in row["limits"]:
                # Preserve every raw outcome. Only the stdout completions
                # and explicit CPU stops in this native panel decide time.
                statuses, valid = Counter(), []
                for trial in test["trials"]:
                    status, source = trial["status"], trial.get("verdict_source")
                    statuses[status] += 1
                    outcomes[status, source, trial.get("reason")] += 1
                    if status in ("Accepted", "Wrong Answer") and source == "stdout":
                        valid.append(False)
                    elif status == "Time Limit Exceeded" and source in ("cpu_time", "cpu_time_final"):
                        valid.append(True)
                    else:
                        other[status] += 1
                limit = test["limit_ms"] * 1_000_000
                over = estimate > limit
                errors.extend((v, over) for v in valid)
                if len(valid) == len(test["trials"]) and len(set(valid)) == 1:
                    unanimous.append((valid[0], over))
                cells.append(dict(case=row["case"], predicted_ns=estimate, limit_ms=test["limit_ms"],
                                  predicted_timeout=over, native=dict(statuses)))
                if name == "ordinary":
                    flag = low <= limit < high
                    cells[-1]["development_band_straddles_limit"] = flag
                    warnings["straddles" if flag else "one_side"].extend((v, over) for v in valid)
        # A native TLE can be caused by an outer wall deadline. Preserve
        # that distinction when reporting agreement with CPU predictions.
        native = [dict(status=status, verdict_source=source, reason=reason, count=count)
                  for (status, source, reason), count in outcomes.items()]
        result[name] = {"trials": model.verdict_errors(errors), "other": dict(other), "native_outcomes": native,
                        "unanimous_limits": model.verdict_errors(unanimous), "cells": cells}
        if name == "ordinary":
            result[name]["by_development_band"] = {k: model.verdict_errors(v) for k, v in warnings.items()}
    return result


def main():
    from . import boundary_panel

    prices = candidates()
    header, rows = independent.load(INPUTS)
    _, limits = boundary_panel.load(LIMITS, INPUTS)
    for key in ("problem", "binary_sha256", "input_sha256"):
        used = {r[key] for r in [*model.calibration_walks(prices["ordinary"]["engine"]), *model.area_walks()]}
        model.require(used.isdisjoint(r[key] for r in rows + limits), "overlap with walk calibration")
    result = dict(model_sha256=model.fingerprint(prices["ordinary"]), capture_model_sha256=header["model_sha256"],
                  native=compare(rows, prices), limits=verdicts(limits, prices))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
