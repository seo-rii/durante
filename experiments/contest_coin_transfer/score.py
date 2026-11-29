"""Evaluate historical native-time fits on a four-input coin panel and an unseen BFS binary."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
from statistics import median

from experiments.contest_shape_clock.corpus import operation_counts
from experiments.contest_shape_clock.ladder import fit_cycles_bytes
from experiments.contest_shape_clock.score import HISTORY, HISTORY_SHA256, project, summarize
from experiments.contest_size_clock.score import work_ns

HERE = Path(__file__).resolve().parent
SHAPES = HERE.parent / "contest_shape_clock" / "results.json"
SHAPES_SHA256 = "adcfec59f084334e88c0a7ac0a31c625487454b6188a92d04eca4fa0d54b660a"
KNOWN = ("bundles", "residue")
SOLVERS = (*KNOWN, "frontier")


def training():
    sizes, shapes = HISTORY.read_bytes(), SHAPES.read_bytes()
    assert hashlib.sha256(sizes).hexdigest() == HISTORY_SHA256
    assert hashlib.sha256(shapes).hexdigest() == SHAPES_SHA256
    ladder = json.loads(sizes)
    panels = ladder["cells"] + json.loads(shapes)["primary"]["cells"]
    assert len(panels) == 34 and not any(c["solver"] == "frontier" for c in panels)
    per_binary = {}
    for solver in KNOWN:
        selected = [c for c in panels if c["solver"] == solver]
        assert len(selected) == 7
        per_binary[solver] = fit_cycles_bytes(selected)
    endpoints = {solver: sorted([(c["forecast_ns"]["connectivity"], c["median_native_ns"])
                                for c in ladder["cells"] if c["solver"] == solver and c["size"] != "medium"])
                 for solver in KNOWN}
    operations = operation_counts()
    amounts = sorted((operations[c["case"], "bundles"], c["median_native_ns"]) for c in ladder["cells"]
                     if c["solver"] == "bundles" and c["size"] != "medium")
    return dict(prices=ladder["models"]["prices"], global_fit=fit_cycles_bytes(panels), per_binary=per_binary,
                work_endpoints=endpoints, bundle_endpoints=amounts)


def forecasts(model, solver, central, amount_iterations=None):
    # Apply the public policy's prices to these standalone complete counters.
    units = central["instructions"] + central["movs"] + central["stos"]
    assert isinstance(units, int) and units > 0
    pred = {"public_prices": (444139 * units + 999999) // 1000000}
    shared = model["global_fit"]
    pred["shared"] = shared["offset_ns"] + work_ns(shared, central)
    if solver in KNOWN:
        local = model["per_binary"][solver]
        pred["binary_fit"] = local["offset_ns"] + work_ns(local, central)
        w = work_ns(model["prices"], central)
        pred["two_anchors"] = project(w, model["work_endpoints"][solver])[0]
    if solver == "bundles":
        assert isinstance(amount_iterations, int) and amount_iterations > 0
        pred["bundle_iterations"] = project(amount_iterations, model["bundle_endpoints"])[0]
    return pred


def score(rows, cases):
    model = training()
    groups = defaultdict(list)
    for row in rows:
        groups[row["graph"], row["solver"]].append(row)
    cells = []
    for case in cases:
        name, solver = case["case"], case["solver"]
        assert str(case["problem"]) == "3610093" and solver in SOLVERS
        runs = groups.pop((name, solver))
        samples = sorted((r for r in runs if r["mode"] == "native"), key=lambda r: r["rep"])
        measured = sorted((r for r in runs if r["mode"] == "both"), key=lambda r: r["rep"])
        assert len(runs) == 8 and [r["rep"] for r in samples] == list(range(5))
        assert [r["rep"] for r in measured] == list(range(3))
        native = [r["cpu_ns"] for r in samples]
        assert min(native) > 0
        actual = median(native)
        central = {k: median(r["features"][k] for r in measured)
                   for k in ("instructions", "cycles", "bytes", "movs", "stos")}
        predicted = forecasts(model, solver, central, case.get("amount_iterations"))
        cells.append(dict(case=name, solver=solver, native_ns=native, median_native_ns=actual,
                          median_meter_cpu_ns=median(r["cpu_ns"] for r in measured), median_features=central,
                          amount_iterations=case.get("amount_iterations"), forecast_ns=predicted,
                          signed_relative_error={k: ns/actual - 1 for k, ns in predicted.items()}))
    assert not groups and len(cells) == 12
    subsets = {s: [c for c in cells if c["solver"] == s] for s in SOLVERS}
    assert len({c["case"] for c in cells}) == 4 and all(len(v) == 4 for v in subsets.values())
    return dict(training_sha256=[HISTORY_SHA256, SHAPES_SHA256], model=model, cells=cells, overall=summarize(cells),
                by_solver={s: summarize(v) for s, v in subsets.items()})
