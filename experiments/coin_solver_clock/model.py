"""Price three exact minimum-coin executables from a complete main-image branch histogram."""
from hashlib import sha256
import json
from pathlib import Path

from experiments.frontier_fill_clock.score import interpolate
from experiments.frontier_locality_clock.single_pass import model as frontier_model

MODEL_FILE = Path(__file__).with_name("model-v1.json")
MODEL_SHA256 = "406e84168a63f6a921edb1518154f158d78526d7396cdaa9694a94d5b6005df4"


def load_model(path=MODEL_FILE):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != MODEL_SHA256:
        raise ValueError("coin solver model digest does not match")
    model = json.loads(raw)
    if model["version"] != 1 or model["sources"]["frontier_model_sha256"] != frontier_model.MODEL_SHA256:
        raise ValueError("coin solver model version or frontier calibration changed")
    model["frontier"] = frontier_model.load_model()
    model["bundle_visit_price"] = next(s["ns_per_hot_visit"] for s in model["solvers"].values() if s["solver"] == "bundles")
    return model


def count(sites, offset):
    value = sites.get(str(offset), 0)
    if type(value) is not int or not 0 <= value < 2**64 - 1:
        raise ValueError(f"invalid branch count at {offset}")
    return value


def predict(model, executable_sha256, sites):
    """Price validated decimal-offset counters. An absent site has zero visits in a complete report."""
    source = model["sources"]
    result = dict(solver=None, executable_sha256=executable_sha256, authority="diagnostic_only",
                  reference="AMD Milan, single hardware thread", clock_model_sha256=MODEL_SHA256,
                  runtime_registration_sha256=source["loop_registration_sha256"],
                  state="unsupported_executable", forecast_method=None, forecast_ns=None,
                  primary_calibration_sha256=None, hot_only_forecast_ns=None, hot_site=None, hot_visits=None,
                  hot_only_range=None, hot_only_support=None, hot_only_calibration_sha256=source["loop_results_sha256"],
                  transfer_forecast_ns=None, transfer_method=None, fallback_site=None, fallback_visits=None,
                  fallback_support=None, observer_sha256=None, cpuid_profile=None)
    identity = model["solvers"].get(executable_sha256)
    if identity is None:
        return result
    solver = identity["solver"]
    hot = count(sites, identity["hot_site"])
    lower, upper = identity["hot_range"]
    support = "inside_historical_range"
    if hot < lower:
        support = "below_historical_range"
    elif hot > upper:
        support = "above_historical_range"
    price = identity["offset_ns"] + identity["ns_per_hot_visit"] * hot
    result.update(solver=solver, state="priced", forecast_method="binary_hot", forecast_ns=price,
                  primary_calibration_sha256=source["loop_results_sha256"], hot_only_forecast_ns=price,
                  hot_site=identity["hot_site"], hot_visits=hot, hot_only_range=[lower, upper], hot_only_support=support,
                  cpuid_profile="x86-64-v2", observer_sha256=model["runtime_files"]["profile/libloop_profile.so"])
    if solver == "residue":
        site = model["residue_fallback_site"]
        fallback = count(sites, site)
        result.update(fallback_site=site, fallback_visits=fallback,
                      fallback_support="unobserved_path" if fallback else "historical_no_fallback",
                      transfer_method="residue_hot_plus_bundle_fallback_price",
                      transfer_forecast_ns=price + model["bundle_visit_price"] * fallback)
    elif solver == "frontier":
        fmodel = model["frontier"]
        reads = count(sites, fmodel["eligible_site"])
        if reads > hot or hot >= 2**62:
            raise ValueError("invalid eligible or queue visit count")
        fill = count(sites, fmodel["fill_site"])
        startup = interpolate(fmodel["knots"], "fill_visits", fill)
        rates = fmodel["prices"]["bounds_rejections"]
        rejected = hot - reads
        estimate = None if startup is None else startup + sum((rates["queue"] * hot, rates["rejections"] * rejected))
        result.update(forecast_method="bounds_rejections", forecast_ns=estimate,
                      primary_calibration_sha256=source["frontier_model_sha256"],
                      state="outside_fill_range" if startup is None else "priced", queue_visits=hot,
                      fill_site=int(fmodel["fill_site"]), fill_visits=fill, eligible_site=fmodel["eligible_site"],
                      eligible_visits=reads, bounds_rejections=rejected,
                      fill_range=[int(fmodel["knots"][0]["fill_visits"]), int(fmodel["knots"][-1]["fill_visits"])])
    return result
