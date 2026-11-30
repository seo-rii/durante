"""Generate the twelve frozen forecasts with the exact executable on each ordinary input."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_short_clock.prepare import encoded
from experiments.residue_fallback_clock.corpus import cases
from experiments.residue_fallback_clock.model import load_model, measure


def capture(executable, registered_files):
    forecasts = {}
    model = load_model()
    for row in cases():
        result, ins, outs = measure(model, executable, registered_files, BytesIO(row["stdin"].encode()))
        if ins != row["input_sha256"] or outs != row["stdout_sha256"] or result["fallback_visits"] != row["expected_iterations"]:
            raise ValueError(f"input, answer or fallback loop differs in {row['case']}")
        forecasts[row["case"]] = result
    return encoded(forecasts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--executable", type=Path, required=True)
    cli.add_argument("--registered-files", type=Path, required=True)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    data = capture(args.executable, args.registered_files)
    path = HERE / "capture.json"
    if args.write:
        path.write_bytes(data)
    elif path.read_bytes() != data:
        raise SystemExit("forecast bytes differ")
    print(sha256(data).hexdigest(), path.name)
