"""Profile one input on the registered frontier ELF and price its queue and fill counts."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.frontier_fill_clock import estimate_input as original
from experiments.frontier_locality_clock import input_profile, score
from experiments.frontier_locality_clock.combined_report import parse_combined
from experiments.frontier_locality_clock.single_pass.model import MODEL_SHA256, load_model

CLIENT_SHA256 = "c9beaa0f733599f929f7d1c6c53913a62d2d26eca90981861a793b5a8a32ffb8"
CLIENT_NAME = "profile/libfrontier_single_pass.so"
HISTOGRAM_CLIENT_SHA256 = "eeda947593ad9bc219199b4b6f35449fe7372479d950313664976da766b853f3"


def estimate(source, client, input_stream, comparisons=False, bounds_only=False):
    if not __debug__:
        raise ValueError("enable Python assertions to validate registered evidence")
    if bounds_only and (client is not None or comparisons):
        raise ValueError("the bounds-only mode uses the registered histogram client")
    if not bounds_only and client is None:
        raise ValueError("supply --client or select --bounds-comparison")
    model = load_model()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        original.install_registered_files(source, root)
        if bounds_only:
            ins, outs, sites = input_profile.profile_input(root, input_stream, root / "profile/libloop_profile.so",
                                                          original.parse_histogram)
            q, f, reads = score.features_from_profiles((sites,), model)
            if reads > q:
                raise ValueError("eligible visits exceed queue visits")
            rejected = q - reads
            rates = model["prices"]["bounds_rejections"]
            startup = original.interpolate(model["knots"], "fill_visits", f)
            bound = None if startup is None else startup + sum((rates["queue"] * q, rates["rejections"] * rejected))
            result = input_profile.baseline(model, ins, outs, q, f)
            result.update(forecast_method=score.BASELINE, forecast_model_sha256=MODEL_SHA256,
                          observer_sha256=HISTOGRAM_CLIENT_SHA256, eligible_site=int(score.ELIGIBLE),
                          eligible_visits=reads, bounds_rejections=rejected,
                          comparison_forecasts_ns={"bounds_rejections": bound},
                          comparison_historical_features_sha256=score.FEATURE_SHA)
            return result
        input_profile.copy_checked(client, root / CLIENT_NAME, CLIENT_SHA256, CLIENT_NAME)
        ins, outs, measured = input_profile.profile_input(root, input_stream, root / CLIENT_NAME, parse_combined)
    q, f = measured["queue_visits"], measured["fill_visits"]
    local = measured["locality"]
    if (measured["queue_site"], measured["fill_site"]) != (int(model["queue_site"]), int(model["fill_site"])):
        raise ValueError("observed sites differ from calibration")
    result = input_profile.baseline(model, ins, outs, q, f)
    result.update({k: local[k] for k in ("read_site", "reads", "misses", "line_bytes", "sets")})
    result.update(observer_sha256=CLIENT_SHA256, forecast_method=score.BASELINE, forecast_model_sha256=MODEL_SHA256)
    if comparisons:
        forecasts = score.forecast(model, q, f, local["reads"], local["misses"])
        if forecasts[score.BASELINE] != result["forecast_ns"]:
            raise ValueError("baseline forecast differs between calibrations")
        result.update(comparison_forecasts_ns=forecasts, comparison_historical_features_sha256=score.FEATURE_SHA)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registered-files", type=Path, required=True, metavar="DIR",
                        help="directory containing the six registered frontier runtime, histogram and executable files")
    input_mode = parser.add_mutually_exclusive_group(required=True)
    input_mode.add_argument("--client", type=Path, help="pinned libfrontier_single_pass.so")
    input_mode.add_argument("--bounds-comparison", action="store_true",
                            help="price rejected-neighbor work using only the original histogram client")
    parser.add_argument("--stdin", type=argparse.FileType("rb"), required=True, metavar="FILE",
                        help="contest input, or - for standard input")
    parser.add_argument("--locality-comparisons", action="store_true", help="include the four frozen study estimates")
    args = parser.parse_args()
    try:
        result = estimate(args.registered_files, args.client, args.stdin, args.locality_comparisons, args.bounds_comparison)
    except (ValueError, OSError, AssertionError) as exc:
        parser.exit(2, f"cannot estimate input: {exc or 'invalid measurement evidence'}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))
