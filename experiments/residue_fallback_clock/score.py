"""Compare twelve preregistered residue fallback forecasts with one independent boot."""
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from experiments.residue_fallback_clock.model import (REGISTRATION_SHA, RESIDUE_ELF, TRAINING, checked,
                                                      load_model, predict)

HERE = Path(__file__).resolve().parent
CAPTURE_SHA = "acc8ce553cb8c911248e5097c44d40563ebbcffa29a02f31a7a8f35c7cfc9a30"
PANEL_SHA = "f0499f386b954b537582266f6c218170ca1666fcad6e95999b4390cdaa4f0cf8"
MODELS = {"heap": "heap_forecast_ns", "transfer": "transfer_forecast_ns", "fitted": "forecast_ns"}


def summarize(cells):
    summary = {}
    for key in MODELS:
        errors = [abs(cell["signed_relative_error"][key]) for cell in cells]
        summary[key] = dict(cases=len(cells), within_20_percent=sum(error <= .20 for error in errors),
                            median_absolute_relative_error=median(errors), worst_absolute_relative_error=max(errors))
    return summary


def passes(accuracy):
    return (accuracy["cases"] == 12 and accuracy["within_20_percent"] >= 10 and
            accuracy["worst_absolute_relative_error"] < .35)


def score(rows, cases):
    model = load_model()
    capture = json.loads(checked(HERE / "capture.json", CAPTURE_SHA))
    registration = json.loads(checked(HERE / "registration.json", PANEL_SHA))
    prior = json.loads(checked(TRAINING / "registration.json", REGISTRATION_SHA))
    history_hashes = {c["input_sha256"] for c in prior["cases"]}
    expected = {r["case"]: r for r in registration["cases"]}
    hashes = {r["input_sha256"] for r in cases}
    if len(cases) != 12 or len(hashes) != 12 or hashes & history_hashes or set(capture) != set(expected):
        raise ValueError("invalid or overlapping prospective inventory")
    if [r["sha256"] for r in registration["files"] if r["file"] == "bin/residue"] != [RESIDUE_ELF]:
        raise ValueError("unregistered residue solver")
    groups = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        name, mode, rep = r["graph"], r["mode"], r["rep"]
        if (name not in expected or r["solver"] != "residue" or mode not in {"native", "histogram"} or
                r["stdout_sha256"] != expected[name]["stdout_sha256"] or type(r["cpu_ns"]) is not int or
                r["cpu_ns"] <= 0 or type(rep) is not int or rep in groups[name][mode]):
            raise ValueError("unexpected or duplicate guest trial")
        groups[name][mode][rep] = r
    cells = []
    for case in sorted(cases, key=lambda c: c["case"]):
        name = case["case"]
        registered = expected.pop(name, None)
        if registered is None or any(case.get(k) != v for k, v in registered.items()):
            raise ValueError("changed prospective case metadata")
        trial = groups.pop(name, {})
        native, hist = trial.get("native", {}), trial.get("histogram", {})
        if set(native) != set(range(7)) or set(hist) != {0, 1}:
            raise ValueError("missing native or profile repeat")
        frozen = capture[name]
        for row in hist.values():
            if predict(model, row["sites"]) != frozen:
                raise ValueError("guest counters or forecasts differ from blind CLI receipt")
        if frozen["fallback_visits"] != case["expected_iterations"] or frozen["fallback_visits"] <= 0:
            raise ValueError("wrong fallback path or iteration count")
        native_ns = [native[i]["cpu_ns"] for i in range(7)]
        hist_ns = [hist[i]["cpu_ns"] for i in range(2)]
        actual = median(native_ns)
        forecasts = {k: frozen[field] for k, field in MODELS.items()}
        cells.append(dict(case=name, family=case["family"], scale=case["scale"], input_sha256=case["input_sha256"],
                          stdout_sha256=case["stdout_sha256"], executable_sha256=RESIDUE_ELF,
                          hot_visits=frozen["hot_visits"], fallback_visits=frozen["fallback_visits"],
                          native_ns=native_ns, median_native_ns=actual, histogram_cpu_ns=hist_ns,
                          histogram_over_native=median(hist_ns)/actual, forecast_ns=forecasts,
                          signed_relative_error={k: (v-actual)/actual for k,v in forecasts.items()}))
    families = sorted({c["family"] for c in cells})
    scales = sorted({c["scale"] for c in cells})
    if (expected or groups or len(families) != 4 or len(scales) != 3 or
            len({(c["family"], c["scale"]) for c in cells}) != 12):
        raise ValueError("incomplete family-by-size cross")
    result = summarize(cells)
    return dict(cells=cells, overall=result, fitted_meets_boot_gate=passes(result["fitted"]),
                by_family={f: summarize([c for c in cells if c["family"] == f]) for f in families},
                by_scale={str(s): summarize([c for c in cells if c["scale"] == s]) for s in scales},
                median_histogram_over_native=median(c["histogram_over_native"] for c in cells))
