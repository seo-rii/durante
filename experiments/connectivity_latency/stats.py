"""Replay absolute clock accuracy and collection costs from completed trials."""
from collections import Counter
from statistics import median

from model import predict
from study import GRAPHS, MODES, NEW, SOLVERS, TRAIN, feature, forecasts


LIMIT = 64_000_000
BASE_COUNTERS = ("instructions", "movs", "stos")
BOOTS = ("primary", "repeat")


def _three(rows):
    ordered = sorted(rows, key=lambda r: r["rep"])
    if [r["rep"] for r in ordered] != [0, 1, 2]:
        raise ValueError("incomplete or duplicate repetitions")
    return ordered


def _describe(values):
    middle = median(values)
    return dict(by_repetition=values, first=values[0], minimum=min(values), median=middle, maximum=max(values),
                distinct=len(set(values)), spread_ppm=(max(values) - min(values)) * 1e6 / middle if middle else None)


def _historical_indices(known):
    native, labels, counters = {}, {}, {}
    for boot in BOOTS:
        for graph in GRAPHS:
            for solver in SOLVERS:
                journal = known[boot]
                key = (graph, solver)
                full = [r for r in journal if r["cell"] == [graph, solver, 4000, "full-clock"]]
                runs = _three(r for r in full if r["arm"] == "native")
                if any(r["result"]["status"] != "Accepted" for r in runs):
                    raise ValueError("censored ample native reference")
                native[boot, key] = [r["result"]["cpu_time_ns"] for r in runs]
                runs = _three(r for r in journal if r["arm"] == "native" and
                              r["cell"] == [graph, solver, 64, "correct"])
                statuses = [r["result"]["status"] for r in runs]
                if not set(statuses) <= {"Accepted", "Time Limit Exceeded"}:
                    raise ValueError("unexpected historical nominal native verdict")
                labels.setdefault(key, []).extend("AC" if s == "Accepted" else "TLE" for s in statuses)
                runs = _three(r for r in full if r["arm"] == "candidate")
                values = []
                for r in runs:
                    if r["result"]["status"] != "Accepted":
                        raise ValueError("historical full-clock trial did not complete")
                    measured = r["result"]["work_measurement"]
                    if not measured["complete"]:
                        raise ValueError("incomplete historical counters")
                    rep = measured["rep_breakdown"]
                    values.append(dict(instructions=measured["instructions"], movs=rep["movs_bytes"],
                                       stos=rep["stos_bytes"]))
                counters[boot, key] = values
    return native, labels, counters


def _verdict(predicted, labels):
    if len(set(labels)) != 1:
        return "mixed_native"
    forecast = "AC" if predicted <= LIMIT else "TLE"
    return ("correct_" if forecast == labels[0] else "false_") + forecast


def _cell(key, reference, labels, predictions):
    native = median(reference)
    if min(reference) <= 0:
        raise ValueError("nonpositive native CPU")
    return dict(graph=key[0], solver=key[1], native_cpu_ns=reference, native_median_ns=native,
                native_median_category="AC" if native <= LIMIT else "TLE",
                native_spread_ppm=_describe(reference)["spread_ppm"], nominal_labels=labels,
                predictions={method: dict(predicted_ns=estimate, signed_error_percent=100 * (estimate-native) / native,
                                          within_20_percent=abs(estimate - native) <= native / 5,
                                          predicted_category="AC" if estimate <= LIMIT else "TLE",
                                          verdict=_verdict(estimate, labels))
                             for method, estimate in predictions.items()})


def _metrics(cells, methods):
    report = {}
    for method in methods:
        items = [c["predictions"][method] for c in cells]
        errors = [abs(item["signed_error_percent"]) for item in items]
        verdicts = Counter(item["verdict"] for item in items)
        report[method] = dict(cells=len(items), within_20_percent=sum(item["within_20_percent"] for item in items),
                              median_absolute_error_percent=median(errors), worst_absolute_error_percent=max(errors),
                              verdicts={key: verdicts[key] for key in
                                        ("correct_AC", "correct_TLE", "false_AC", "false_TLE", "mixed_native")})
    return report


def _counter_summary(series):
    return {name: _describe([row[name] for row in series]) for name in series[0]}


def _counter_diff(left, right, keys):
    result = {kind: {name: right[name][kind] - left[name][kind] for name in keys} for kind in ("first", "median")}
    result["by_repetition"] = {name: [v - u for u, v in zip(left[name]["by_repetition"], right[name]["by_repetition"])]
                               for name in keys}
    return result


def _range(values):
    return dict(cells=len(values), minimum=min(values), median=median(values), maximum=max(values))


def _order(accepted, exceeded):
    return "AC_lower" if accepted < exceeded else "TLE_lower" if accepted > exceeded else "tie"


def score(rows, prices, known, plan):
    """Compare standalone features with archived HTTP medians and fresh native launches."""
    if [(r["graph"], r["solver"]) for r in plan["training"]] != list(TRAIN):
        raise ValueError("unexpected training cells")
    native, labels, historical_counters = _historical_indices(known)
    fresh_forecasts = forecasts(rows, prices)
    methods = list(next(iter(fresh_forecasts.values())))
    known_cells = {boot: {} for boot in BOOTS}
    fresh, signal, predictions = [], {}, {}
    cost_cells, counter_cells = [], []
    for graph in GRAPHS:
        for solver in (*SOLVERS, NEW):
            key = graph, solver
            runs = {m: _three(r for r in rows if (r["graph"], r["solver"], r["mode"]) == (*key, m))
                    for m in (MODES + ("native",) if solver == NEW else MODES)}
            signal[key] = feature(rows, graph, solver)
            if solver == NEW:
                predictions[key] = fresh_forecasts[graph]
                reference = [r["cpu_ns"] for r in runs["native"]]
                verdicts = ["AC" if ns <= LIMIT else "TLE" for ns in reference]
                fresh.append(_cell(key, reference, verdicts, predictions[key]))
            else:
                predictions[key] = predict(prices, signal[key])
                for boot in BOOTS:
                    known_cells[boot][key] = _cell(key, native[boot, key], labels[key], predictions[key])
                reference = native["primary", key]

            mode_cpu = {m: [r["cpu_ns"] for r in runs[m]] for m in MODES}
            wall = {m: [r["end_ns"] - r["start_ns"] for r in runs[m]] for m in runs}
            if min(reference) <= 0 or any(min(values) <= 0 for values in (*mode_cpu.values(), *wall.values())):
                raise ValueError("nonpositive trial duration")
            cost = dict(graph=graph, solver=solver, reference_cpu_ns=reference, mode_cpu_ns=mode_cpu, wall_ns=wall,
                        ratio_to_native={m: median(values) / median(reference) for m, values in mode_cpu.items()},
                        ratio_to_ordinary={m: median(values) / median(mode_cpu["ordinary"]) for m, values in mode_cpu.items()},
                        elapsed_ratio_to_ordinary={m: median(wall[m]) / median(wall["ordinary"]) for m in MODES})
            if solver == NEW:
                cost["cpu_ratio_to_native_by_repetition"] = {
                    m: [v / ref for v, ref in zip(mode_cpu[m], reference)] for m in MODES}
                cost["elapsed_ratio_to_native"] = {m: median(wall[m]) / median(wall["native"]) for m in MODES}
            cost_cells.append(cost)

            modes = {m: _counter_summary([r["features"] for r in runs[m]]) for m in MODES}
            comparison = dict(graph=graph, solver=solver, standalone=modes, standalone_minus_ordinary={
                m: _counter_diff(modes["ordinary"], modes[m], BASE_COUNTERS) for m in ("latency", "both")})
            comparison["both_minus_latency"] = _counter_diff(modes["latency"], modes["both"], ("cycles",))
            if solver != NEW:
                hist = {b: _counter_summary(historical_counters[b, key]) for b in BOOTS}
                comparison.update(http_full_clock=hist, ordinary_minus_http={
                    b: _counter_diff(hist[b], modes["ordinary"], BASE_COUNTERS) for b in BOOTS})
            counter_cells.append(comparison)

    grouped = {
        "training": list(TRAIN),
        "tree_known_solvers": [(GRAPHS[-1], s) for s in SOLVERS[:4]],
        "known_graphs_added_solvers": [(g, s) for g in GRAPHS[:3] for s in SOLVERS[4:]],
        "tree_added_solvers": [(GRAPHS[-1], s) for s in SOLVERS[4:]],
        "historical_holdout": [(g, s) for g in GRAPHS for s in SOLVERS if (g, s) not in TRAIN],
    }
    archived = {b: dict(cells=list(cells.values()),
                        groups={name: _metrics([cells[k] for k in cohort], methods) for name, cohort in grouped.items()})
                for b, cells in known_cells.items()}

    costs = {}
    for name, same_guest in (("historical_primary_http", False), ("fresh_standalone", True)):
        cells = [c for c in cost_cells if (c["solver"] == NEW) == same_guest]
        metrics = ["ratio_to_native", "ratio_to_ordinary", "elapsed_ratio_to_ordinary"]
        if same_guest:
            metrics.append("elapsed_ratio_to_native")
        costs[name] = {metric: {m: _range([c[metric][m] for c in cells]) for m in MODES} for metric in metrics}
        costs[name]["median_elapsed_ns"] = {m: _range([median(c["wall_ns"][m]) for c in cells]) for m in MODES}
        costs[name]["median_cpu_ns"] = {m: _range([median(c["mode_cpu_ns"][m]) for c in cells]) for m in MODES}
        costs[name]["cells"] = cells

    ac, tle = ("dc-tree", "rebuild"), ("dc-braided", "component_scan")
    paradox = dict(AC=list(ac), TLE=list(tle), historical_nominal_labels={"AC": labels[ac], "TLE": labels[tle]},
                   historical_native_median_ns={b: {"AC": median(native[b, ac]), "TLE": median(native[b, tle])} for b in BOOTS},
                   counters={k: {"AC": x, "TLE": signal[tle][k], "order": _order(x, signal[tle][k])}
                             for k, x in signal[ac].items()},
                   methods={m: {"AC": x, "TLE": predictions[tle][m], "order": _order(x, predictions[tle][m]),
                                "both_classified_correctly": (x <= LIMIT < predictions[tle][m] and
                                                               set(labels[ac]) == {"AC"} and set(labels[tle]) == {"TLE"})}
                            for m, x in predictions[ac].items()})
    comparable = [c for c in counter_cells if "http_full_clock" in c]
    summary = {}
    for boot in BOOTS:
        summary[boot] = {kind: sum(all(v == 0 for v in c["ordinary_minus_http"][boot][kind].values()) for c in comparable)
                         for kind in ("first", "median")}
    for mode in ("latency", "both"):
        summary[mode + "_vs_ordinary"] = {
            kind: sum(all(v == 0 for v in c["standalone_minus_ordinary"][mode][kind].values()) for c in counter_cells)
            for kind in ("first", "median")}
    return dict(methods=methods, threshold_ns=LIMIT, known=archived, fresh=dict(cells=fresh, methods=_metrics(fresh, methods)),
                counterexample=paradox, meter_cost=costs, feature_consistency=dict(cells=counter_cells, matching_cells=summary))
