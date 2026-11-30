"""Profile one input on the registered frontier ELF and price its queue and fill counts."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.frontier_fill_clock import estimate_input as original
from experiments.frontier_locality_clock import score
from experiments.frontier_locality_clock.combined_report import parse_combined

CLIENT_SHA256 = "c9beaa0f733599f929f7d1c6c53913a62d2d26eca90981861a793b5a8a32ffb8"
CLIENT_NAME = "profile/libfrontier_single_pass.so"


def estimate(source, client, input_stream, comparisons=False):
    if not __debug__:
        raise ValueError("enable Python assertions to validate registered evidence")
    model = score.calibration() if comparisons else original.calibration()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        original.install_registered_files(source, root, include_histogram=False)
        original.copy_checked(client, root / CLIENT_NAME, CLIENT_SHA256, CLIENT_NAME)
        ins, outs, measured = original.profile_input(root, input_stream, root / CLIENT_NAME, parse_combined)
    q, f = measured["queue_visits"], measured["fill_visits"]
    local = measured["locality"]
    if (measured["queue_site"], measured["fill_site"]) != (int(model["queue_site"]), int(model["fill_site"])):
        raise ValueError("observed sites differ from calibration")
    result = original.baseline(model, ins, outs, q, f)
    result.update({k: local[k] for k in ("read_site", "reads", "misses", "line_bytes", "sets")})
    result.update(observer_sha256=CLIENT_SHA256, forecast_method=score.BASELINE)
    if comparisons:
        forecasts = score.forecast(model, q, f, local["reads"], local["misses"])
        if forecasts[score.BASELINE] != result["forecast_ns"]:
            raise ValueError("baseline forecast differs between calibrations")
        result.update(comparison_forecasts_ns=forecasts, comparison_historical_features_sha256=score.FEATURE_SHA)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registered-files", type=Path, required=True, metavar="DIR",
                        help="registered bin/frontier and runtime/dynamorio directory")
    parser.add_argument("--client", type=Path, required=True, help="pinned libfrontier_single_pass.so")
    parser.add_argument("--stdin", type=argparse.FileType("rb"), required=True, metavar="FILE",
                        help="contest input, or - for standard input")
    parser.add_argument("--locality-comparisons", action="store_true", help="include the four frozen study estimates")
    args = parser.parse_args()
    try:
        result = estimate(args.registered_files, args.client, args.stdin, args.locality_comparisons)
    except (ValueError, OSError, AssertionError) as exc:
        parser.exit(2, f"cannot estimate input: {exc or 'invalid measurement evidence'}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))
