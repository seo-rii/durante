"""Predict CPU from historical native time and main-image loop frequencies."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from statistics import median

from experiments.contest_coin_transfer.score import SHAPES_SHA256
from experiments.contest_shape_clock.ladder import fit_affine_features
from experiments.contest_shape_clock.score import HISTORY_SHA256, summarize
from experiments.contest_size_clock.score import work_ns

HERE = Path(__file__).resolve().parent
STUDIES = {
    "contest_size_clock": (HISTORY_SHA256, "0c3aad97e726d23456e7654b39cc5417af0680b08a7a8ef214fbc27111631107"),
    "contest_shape_clock": (SHAPES_SHA256, "bd8999a6397d0877191af8cb26d7c648b03e92d16eed3a8b796b9092a0168c8c"),
    "contest_coin_transfer": ("6a43bd69b147ea824f29e86f01c7dfc98f86969c702f1160bfae1ebc6d6f7188",
                              "fe9e3751caed6c2f62e35d69fe9c320d94cd05ef69e3ab58ebc7de22f3503216"),
}
SOLVERS = ("bundles", "residue", "frontier")


def checked(path, sha):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == sha
    return json.loads(data)


def history():
    observations = {}
    for study, (results_sha, registration_sha) in STUDIES.items():
        folder = HERE.parent / study
        registration = checked(folder / "registration.json", registration_sha)
        results = checked(folder / "results.json", results_sha)
        primary = results.get("primary", results)
        eligible = {(r["case"], r["solver"]): r for r in registration["cases"] if str(r["problem"]) == "3610093"}
        for cell in primary["cells"]:
            key = cell["case"], cell["solver"]
            if key not in eligible:
                continue
            features = cell.get("median_features")
            if features is None:
                features = {k: median(v) for k, v in cell["features"].items()}
            assert key not in observations
            observations[key] = (cell["median_native_ns"], features, eligible[key]["input_sha256"])
        if study == "contest_coin_transfer":
            shared = primary["model"]["global_fit"]
    assert Counter(k[1] for k in observations) == {"bundles": 11, "residue": 11, "frontier": 4}
    return shared, observations


def models(cases, groups):
    shared, previous = history()
    counts = defaultdict(Counter)
    training = []
    for case in cases:
        if case["split"] != "history":
            continue
        key = case["case"], case["solver"]
        time, features, input_hash = previous.pop(key)
        assert case["input_sha256"] == input_hash
        row, = groups.pop(key)
        assert row["mode"] == "histogram" and row["rep"] == 0
        sites = row["sites"]
        counts[key[1]].update(sites)
        training.append(dict(solver=key[1], time=time, work=work_ns(shared, features), visits=sum(sites.values()),
                             sites=sites, iterations=case.get("amount_iterations")))
    assert not previous
    selected = {}
    for solver in SOLVERS:
        totals = counts[solver]
        assert totals
        hottest = min(totals, key=lambda site: (-totals[site], int(site)))
        local = [r for r in training if r["solver"] == solver]
        other = [r for r in training if r["solver"] != solver]
        for r in local:
            r["hot"] = r["sites"].get(hottest, 0)

        def fit(rows, *features):
            return fit_affine_features([(r["time"], *[r[k] for k in features]) for r in rows])

        prices = dict(binary_work=fit(local, "work"), binary_hot=fit(local, "hot"),
                      binary_work_hot=fit(local, "work", "hot"), other_work=fit(other, "work"),
                      other_work_visits=fit(other, "work", "visits"))
        if solver == "bundles":
            prices["source_iterations"] = fit(local, "iterations")
        selected[solver] = dict(hottest=hottest, training_cases=len(local), prices=prices)
    return shared, selected


def score(rows, cases):
    groups = defaultdict(list)
    for row in rows:
        groups[row["graph"], row["solver"]].append(row)
    shared, fitted = models(cases, groups)
    cells = []
    for case in cases:
        if case["split"] != "fresh":
            continue
        solver = case["solver"]
        trials = groups.pop((case["case"], solver))
        by_mode = {mode: sorted((r for r in trials if r["mode"] == mode), key=lambda r: r["rep"])
                   for mode in ("native", "histogram", "both")}
        assert len(trials) == 9
        for mode, reps in (("native", 5), ("histogram", 2), ("both", 2)):
            assert [r["rep"] for r in by_mode[mode]] == list(range(reps))
        actuals = [r["cpu_ns"] for r in by_mode["native"]]
        actual = median(actuals)
        central = {k: median(r["features"][k] for r in by_mode["both"]) for k in ("cycles", "bytes")}
        work = work_ns(shared, central)
        sites = [r["sites"] for r in by_mode["histogram"]]
        selected = fitted[solver]
        hot = median(s.get(selected["hottest"], 0) for s in sites)
        visits = median(sum(s.values()) for s in sites)
        inputs = dict(binary_work=[work], binary_hot=[hot], binary_work_hot=[work, hot],
                      other_work=[work], other_work_visits=[work, visits])
        if solver == "bundles":
            inputs["source_iterations"] = [case["amount_iterations"]]
        predictions = {"shared_34": shared["offset_ns"] + work}
        for name, values in inputs.items():
            offset, *slopes = selected["prices"][name]
            predictions[name] = offset + sum(x * y for x, y in zip(slopes, values, strict=True))
        cells.append(dict(case=case["case"], solver=solver, native_ns=actuals, median_native_ns=actual,
                          histogram_cpu_ns=[r["cpu_ns"] for r in by_mode["histogram"]],
                          combined_cpu_ns=[r["cpu_ns"] for r in by_mode["both"]], median_features=central,
                          histogram_repeats_identical=sites[0] == sites[1], total_visits=visits,
                          hottest_site_visits=hot, amount_iterations=case.get("amount_iterations"), forecast_ns=predictions,
                          signed_relative_error={k: t/actual - 1 for k,t in predictions.items()}))
    assert len(cases) == 44 and not groups and len(cells) == 18 and all(min(c["native_ns"]) > 0 for c in cells)
    return dict(historical_models=fitted, shared=shared, cells=cells, overall=summarize(cells),
                by_solver={s: summarize([c for c in cells if c["solver"] == s]) for s in SOLVERS})
