"""Frozen time models and held-out size checks for six contest binaries."""
import hashlib
import json
import tarfile
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "operand_state_cost" / "direct"
CONNECTIVITY = HERE.parent / "connectivity_latency"
DIRECT_SHA = "38ea783e17a7eb839a1ece7a819f93dd2b858c4accd5b8841b4dcd547c34217d"
CONNECTIVITY_SHA = "d220026e69698a407c0c95f0346c76268d89c754f155a5fd8a2de0cbf3c575e5"
PROBLEMS = {
    "20011": ("radix", "block8"),
    "2879": ("block-myers", "one-row"),
    "3610093": ("residue", "bundles"),
}
SIZES = ("small", "medium", "large")


def read_member(study, expected_digest, member):
    path = study / "evidence" / "guest.tar.gz"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected_digest
    with tarfile.open(path) as archive:
        return archive.extractfile("output/" + member).read()


def affine(observations):
    """Fit offset + scale * W to T with nonnegative prices and equal relative-error weights."""
    # Rescale each row by its observed time before solving the two normal equations.
    pairs = list(observations)
    if not pairs or any(w <= 0 or t <= 0 for w, t in pairs):
        raise ValueError("positive work and native time required")
    xs = [(1 / Fraction(t), Fraction(w) / Fraction(t)) for w, t in pairs]
    uu, uv, vv = (sum(a*a for a, _ in xs), sum(a*b for a, b in xs), sum(b*b for _, b in xs))
    u, v = sum(a for a, _ in xs), sum(b for _, b in xs)
    candidates = [(0, v/vv), (u/uu, 0)]
    det = uu*vv - uv*uv
    if det:
        offset, scale = (u*vv - v*uv)/det, (v*uu - u*uv)/det
        if min(offset, scale) >= 0:
            candidates.append((offset, scale))
    offset, scale = min(candidates, key=lambda p: sum((p[0]*a + p[1]*b - 1)**2 for a, b in xs))
    return {"offset_ns": float(offset), "scale": float(scale)}


def work_ns(prices, features):
    return prices["cycles"] * features["cycles"] + prices["bytes"] * features["bytes"]


def frozen_models():
    prices = json.loads(read_member(CONNECTIVITY, CONNECTIVITY_SHA, "fit.json"))["fitted_cycles_bytes"]
    assert prices["instructions"] == 0
    history = [json.loads(line) for line in read_member(PREVIOUS, DIRECT_SHA, "trials.jsonl").splitlines()]
    old = {}
    for problem, solvers in PROBLEMS.items():
        for solver in solvers:
            selected = [r for r in history if (r["graph"], r["solver"]) == (problem, solver)]
            feature = [r["features"] for r in selected if r["arm"] == "candidate"]
            native = [r["cpu_ns"] for r in selected if r["arm"] == "native"]
            assert len(feature) == len(native) == 4
            central = {k: median(f[k] for f in feature) for k in ("cycles", "bytes")}
            old[problem, solver] = work_ns(prices, central), median(native)
    return {
        "prices": prices,
        "pooled": affine(old.values()),
        "held_out": {p: affine([cell for (problem, _), cell in old.items() if p != problem]) for p in PROBLEMS},
        "same_binary": {solver: t/w for (_, solver), (w, t) in old.items()},
    }


def summarize(cells):
    summary = {}
    for name in cells[0]["error"]:
        errors = [abs(c["error"][name]) for c in cells]
        summary[name] = {"within_20_percent": sum(e <= .2 for e in errors), "cases": len(cells),
                         "median_absolute_relative_error": median(errors), "maximum_absolute_relative_error": max(errors)}
    return summary


def score(rows, cases):
    """Score qualified journal rows against the manifest's case, problem, size and solver."""
    models = frozen_models()
    by_key = defaultdict(list)
    for row in rows:
        by_key[row["graph"], row["solver"]].append(row)
    assert len(by_key) == len(cases) == 18
    cells = []
    for case in cases:
        problem, solver, size = str(case["problem"]), case["solver"], case["size"]
        assert size in SIZES and solver in PROBLEMS[problem]
        runs = by_key.pop((case["case"], solver))
        native = sorted((r for r in runs if r["mode"] == "native"), key=lambda r: r["rep"])
        measured = sorted((r for r in runs if r["mode"] == "both"), key=lambda r: r["rep"])
        assert len(runs) == 8 and [r["rep"] for r in native] == list(range(5))
        assert [r["rep"] for r in measured] == list(range(3))
        native_ns = [r["cpu_ns"] for r in native]
        actual = median(native_ns)
        assert min(native_ns) > 0
        features = {k: [r["features"][k] for r in measured] for k in ("instructions","movs","stos","cycles","bytes")}
        work = work_ns(models["prices"], {k: median(v) for k, v in features.items()})
        assert work > 0
        estimates = {"connectivity": work}
        for name, coeff in (("pooled_affine", models["pooled"]), ("other_problems", models["held_out"][problem])):
            estimates[name] = coeff["offset_ns"] + coeff["scale"] * work
        estimates["same_binary"] = models["same_binary"][solver] * work
        cells.append({"case": case["case"], "problem": problem, "solver": solver, "size": size,
                      "native_ns": native_ns, "median_native_ns": actual, "features": features,
                      "median_meter_cpu_ns": median(r["cpu_ns"] for r in measured), "forecast_ns": estimates,
                      "error": {name: t/actual - 1 for name, t in estimates.items()}})
    assert not by_key
    lookup = {(c["solver"], c["size"]): c for c in cells}
    assert len(lookup) == 18
    interpolation = {}
    for solvers in PROBLEMS.values():
        for solver in solvers:
            small, middle, large = [lookup[solver, size] for size in SIZES]
            x, y, z = (c["forecast_ns"]["connectivity"] for c in (small, middle, large))
            if x == z:
                interpolation[solver] = {"defined": False}
                continue
            fraction = (y-x)/(z-x)
            estimate = small["median_native_ns"] + fraction * (large["median_native_ns"] - small["median_native_ns"])
            interpolation[solver] = {"defined": True, "bracketed": 0 <= fraction <= 1, "position": fraction,
                                     "estimate_ns": estimate, "error": estimate/middle["median_native_ns"] - 1}
    return {"models": models, "cells": cells, "overall": summarize(cells),
            "by_size": {s: summarize([c for c in cells if c["size"] == s]) for s in SIZES},
            "by_problem": {p: summarize([c for c in cells if c["problem"] == p]) for p in PROBLEMS},
            "medium_from_endpoints": interpolation}
