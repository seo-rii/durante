"""Prospective native-time forecasts using fixed, previously measured endpoints."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from experiments.contest_shape_clock.corpus import operation_counts
from experiments.contest_shape_clock.ladder import ladder_models
from experiments.contest_size_clock.score import work_ns

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent / "contest_size_clock" / "results.json"
HISTORY_SHA256 = "8d976525b454ac22fd08eca632131cb07d0394587a54c8c17f19fb33eea17569"
PROBLEMS = {"20011": ("radix", "block8"), "3610093": ("residue", "bundles")}


def history():
    data = HISTORY.read_bytes()
    assert hashlib.sha256(data).hexdigest() == HISTORY_SHA256
    previous = json.loads(data)
    endpoints = {(c["solver"], c["size"]): c for c in previous["cells"] if c["size"] in ("small", "large")}
    return previous["models"], ladder_models(previous["cells"]), endpoints


def project(value, endpoints):
    (low, first_ns), (high, last_ns) = endpoints
    if high <= low:
        raise ValueError("increasing calibration work required")
    position = (value - low) / (high - low)
    return first_ns + position * (last_ns - first_ns), position


def summarize(cells):
    errors = defaultdict(list)
    for cell in cells:
        for name, err in cell["signed_relative_error"].items():
            errors[name].append(abs(err))
    return {name: {"cases": len(errs), "within_20_percent": sum(e <= .2 for e in errs),
                   "median_absolute_relative_error": median(errs), "maximum_absolute_relative_error": max(errs)}
            for name, errs in errors.items()}


def score(rows, cases):
    models, ladder, calibration = history()
    operations = operation_counts()
    by_case = defaultdict(list)
    for row in rows:
        by_case[row["graph"], row["solver"]].append(row)
    cells = []
    for case in cases:
        name, solver, problem = case["case"], case["solver"], str(case["problem"])
        assert solver in PROBLEMS[problem]
        runs = by_case.pop((name, solver))
        native = sorted((r for r in runs if r["mode"] == "native"), key=lambda r: r["rep"])
        counted = sorted((r for r in runs if r["mode"] == "both"), key=lambda r: r["rep"])
        assert len(runs) == 8 and [r["rep"] for r in native] == list(range(5))
        assert [r["rep"] for r in counted] == list(range(3))
        native_ns = [r["cpu_ns"] for r in native]
        measured = median(native_ns)
        assert min(native_ns) > 0
        feature_samples = {k: [r["features"][k] for r in counted]
                           for k in ("instructions", "cycles", "bytes", "movs", "stos")}
        central = {k: median(v) for k, v in feature_samples.items()}
        work = work_ns(models["prices"], central)
        anchors = [calibration[solver, size] for size in ("small", "large")]
        predicted = {"pooled": models["pooled"]["offset_ns"] + models["pooled"]["scale"] * work}
        affine = ladder["ladder_affine"]
        predicted["ladder_affine"] = affine["offset_ns"] + affine["scale"] * work
        for label, coeff in (("ladder_cycles_bytes", ladder["ladder_cycles_bytes"]),
                             ("unseen_cycles_bytes", ladder["unseen_cycles_bytes"][problem])):
            predicted[label] = coeff["offset_ns"] + work_ns(coeff, central)
        positions = {}
        predicted["anchored_work"], positions["anchored_work"] = project(
            work, [(c["forecast_ns"]["connectivity"], c["median_native_ns"]) for c in anchors])
        operation_count = operations.get((name, solver))
        if solver in ("block8", "bundles"):
            assert operation_count is not None and operation_count > 0
            predicted["anchored_operations"], positions["anchored_operations"] = project(
                operation_count, [(operations[c["case"], solver], c["median_native_ns"]) for c in anchors])
        cells.append({"case": name, "solver": solver, "problem": problem, "native_ns": native_ns,
                      "median_native_ns": measured, "features": feature_samples, "work_ns": work,
                      "operation_count": operation_count, "position_between_anchors": positions,
                      "median_meter_cpu_ns": median(r["cpu_ns"] for r in counted), "forecast_ns": predicted,
                      "signed_relative_error": {k: v / measured - 1 for k, v in predicted.items()}})
    assert not by_case and len(cells) == len({(c["case"], c["solver"]) for c in cells}) == 16
    by_solver = {}
    for solvers in PROBLEMS.values():
        for solver in solvers:
            selected = [c for c in cells if c["solver"] == solver]
            assert len(selected) == 4
            by_solver[solver] = summarize(selected)
    return {"calibration_sha256": HISTORY_SHA256, "ladder_models": ladder, "overall": summarize(cells),
            "by_solver": by_solver, "cells": cells}
