"""Score preregistered forecasts and compare algorithms on identical input bytes."""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from statistics import median

from experiments.coin_solver_clock.model import load_model, predict

HERE = Path(__file__).resolve().parent
FORECAST_SHA = "0dcc25899e31d25815ae017b519e53ebc6803f5db5865f428f75b7a56f506928"
METHODS = ("selected", "hot_only", "residue_transfer")
SOLVERS = ("bundles", "frontier", "residue")


def summarize(cells):
    result = {}
    for method in METHODS:
        population = [c for c in cells if method != "residue_transfer" or c["solver"] == "residue"]
        priced = [c for c in population if c["forecast_ns"][method] is not None]
        errors = [abs(c["forecast_ns"][method] / c["median_native_ns"] - 1) for c in priced]
        result[method] = dict(cases=len(population), priced=len(priced),
                              within_20_percent=sum(e <= .20 for e in errors),
                              median_absolute_relative_error=median(errors) if errors else None,
                              worst_absolute_relative_error=max(errors) if errors else None)
    return result


def sign(value):
    return (value > 0) - (value < 0)


def comparisons(cells):
    grouped = defaultdict(dict)
    for c in cells:
        group = grouped[c["case"]]
        if c["solver"] in group:
            raise ValueError("duplicate solver for the same input")
        group[c["solver"]] = c
    pairs, deadlines = [], []
    for name, group in sorted(grouped.items()):
        if set(group) != set(SOLVERS) or len({c["input_sha256"] for c in group.values()}) != 1:
            raise ValueError("solver comparison requires all three executables on identical input")
        for a, b in combinations(SOLVERS, 2):
            left, right = group[a], group[b]
            pa, pb = left["forecast_ns"]["selected"], right["forecast_ns"]["selected"]
            actual = sign(left["median_native_ns"] - right["median_native_ns"])
            separate = max(left["native_ns"]) < min(right["native_ns"]) or max(right["native_ns"]) < min(left["native_ns"])
            predicted = None if pa is None or pb is None else sign(pa - pb)
            pairs.append(dict(case=name, left=a, right=b, median_order=actual, forecast_order=predicted,
                              native_ranges_separate=separate, agrees=None if predicted is None else predicted == actual))

        # Select a whole-ms boundary from the fixed forecasts before inspecting CPU.
        estimates = [c["forecast_ns"]["selected"] for c in group.values()]
        if None in estimates:
            deadlines.append(dict(case=name, budget_ms=None, solvers={}))
            continue
        budget_ms = max(1, int((min(estimates) + max(estimates)) / 2_000_000 + .5))
        limit = budget_ms * 1_000_000
        routes = {}
        for solver, c in group.items():
            above = sum(ns > limit for ns in c["native_ns"])
            native = "above" if above == len(c["native_ns"]) else "within" if above == 0 else "mixed"
            observed = "above" if c["forecast_ns"]["selected"] > limit else "within"
            routes[solver] = dict(native_above=above, native=native, forecast=observed,
                                  agrees=None if native == "mixed" else native == observed)
        deadlines.append(dict(case=name, budget_ms=budget_ms, solvers=routes))
    clear = [r for r in pairs if r["native_ranges_separate"]]
    decidable = [x for d in deadlines for x in d["solvers"].values() if x["agrees"] is not None]
    return dict(pairs=pairs, pair_count=len(pairs), separated_pairs=len(clear),
                separated_correct=sum(r["agrees"] is True for r in clear),
                separated_unpriced=sum(r["agrees"] is None for r in clear),
                deadlines=deadlines, unanimous_sides=len(decidable),
                unanimous_correct=sum(x["agrees"] for x in decidable),
                mixed_sides=sum(x["native"] == "mixed" for d in deadlines for x in d["solvers"].values()))


def score(rows, cases):
    model = load_model()
    raw = (HERE / "forecasts.json").read_bytes()
    if sha256(raw).hexdigest() != FORECAST_SHA:
        raise ValueError("different preregistered forecasts")
    blind = json.loads(raw)
    registration = json.loads((HERE / "registration.json").read_bytes())
    binaries = {f["file"]: f["sha256"] for f in registration["files"]}
    expected = {(c["case"], c["solver"]): c for c in cases}
    if len(expected) != len(cases) or len(expected) != 36 or len(blind) != 12:
        raise ValueError("incomplete registered solver matrix")
    samples = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        key = (r["graph"], r["solver"])
        reps = samples[key][r["mode"]]
        if r["rep"] in reps or r["cpu_ns"] <= 0 or r["stdout_sha256"] != expected[key]["stdout_sha256"]:
            raise ValueError("duplicate sample, invalid CPU time or unexpected stdout")
        reps[r["rep"]] = r
    cells = []
    for (name, solver), case in sorted(expected.items()):
        trials = samples.pop((name, solver))
        if set(trials) != {"native", "histogram"} or trials["native"].keys() != set(range(7)) or trials["histogram"].keys() != {0,1}:
            raise ValueError("incomplete native or histogram repeats")
        frozen = blind[name][solver]
        if frozen["executable_sha256"] != binaries["bin/" + solver]:
            raise ValueError("forecast executable differs from the registered guest binary")
        for r in trials["histogram"].values():
            if predict(model, frozen["executable_sha256"], r["sites"]) != frozen or frozen["solver"] != solver:
                raise ValueError("measured counters or forecast differ from the frozen executable/input")
        times = [trials["native"][i]["cpu_ns"] for i in range(7)]
        hist_cpu = [trials["histogram"][i]["cpu_ns"] for i in range(2)]
        price = dict(selected=frozen["forecast_ns"], hot_only=frozen["hot_only_forecast_ns"],
                     residue_transfer=frozen.get("transfer_forecast_ns") if solver == "residue" else None)
        cells.append(dict(case=name, solver=solver, family=case["family"], scale=case["scale"],
                          input_sha256=case["input_sha256"], stdout_sha256=case["stdout_sha256"],
                          native_ns=times, median_native_ns=median(times), histogram_cpu_ns=hist_cpu,
                          histogram_over_native=median(hist_cpu)/median(times), forecast_ns=price, observation=frozen))
    if samples or {(n,s) for n,items in blind.items() for s in items} != set(expected):
        raise ValueError("unregistered cells in journal or blind forecasts")
    return dict(cells=cells, overall=summarize(cells), comparisons=comparisons(cells),
                by_solver={s:summarize([c for c in cells if c["solver"] == s]) for s in SOLVERS},
                by_family={f:summarize([c for c in cells if c["family"] == f]) for f in sorted({c["family"] for c in cells})})
