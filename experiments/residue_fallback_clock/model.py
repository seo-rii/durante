"""Estimate native CPU of the registered residue solver using its measured fallback loop."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
from statistics import median
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock import estimate_input as old_operator
from experiments.coin_solver_clock import model as previous
from experiments.contest_loop_clock.guest import parse_histogram

TRAINING = HERE.parent / "coin_solver_clock"
PRIMARY_SHA = "c34618e5ad3d8b1a190777308aaa710b747935cb8d6fbcf512db1da249188cc8"
REGISTRATION_SHA = "3afe167d4629c2a301284eb40052fbc4d12f1677d3294938f3e82251641dfd86"
FORECAST_SHA = "0dcc25899e31d25815ae017b519e53ebc6803f5db5865f428f75b7a56f506928"
RESIDUE_ELF = "cce5b02b3bc7c1eb0364b5423e8331d76ae9a460704f55bb2b62bd91a65ebb9b"
TRAINING_CASES = ("coin-fallback-x1", "coin-fallback-x3", "coin-fallback-x7")
SLOPE = Fraction(74537169745204818280901, 73309115073987044442112)
load_model = previous.load_model


def checked(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"changed frozen source: {path.name}")
    return raw


def derive_slope(archive_path=TRAINING / "evidence/primary/guest.tar.gz"):
    """Price extra fallback work from just three primary medians, holding the heap equation fixed."""
    registration = json.loads(checked(TRAINING / "registration.json", REGISTRATION_SHA))
    plans = json.loads(checked(TRAINING / "forecasts.json", FORECAST_SHA))
    model = load_model()
    times, hist = defaultdict(dict), defaultdict(dict)
    with tarfile.open(fileobj=io.BytesIO(checked(archive_path, PRIMARY_SHA))) as archive:
        for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
            name, rep = row["graph"], row["rep"]
            if name not in TRAINING_CASES or row["solver"] != "residue":
                continue
            if row["stdout_sha256"] != registration["expected"][name]:
                raise ValueError("historical solver output changed")
            if row["mode"] == "native":
                cpu = (row["user_us"] + row["system_us"]) * 1000
                if row["cpu_ns"] != cpu or cpu <= 0 or rep in times[name]:
                    raise ValueError("invalid historical native sample")
                times[name][rep] = cpu
            else:
                if row["mode"] != "histogram" or rep in hist[name]:
                    raise ValueError("invalid historical profile sample")
                raw = archive.extractfile(f'output/t{row["index"]:03d}/histogram.json').read()
                if sha256(raw).hexdigest() != row["histogram_sha256"]:
                    raise ValueError("historical histogram digest changed")
                sites = parse_histogram(raw, row["pid"])
                obs = previous.predict(model, RESIDUE_ELF, sites)
                if obs != plans[name]["residue"]:
                    raise ValueError("historical frozen forecast changed")
                hist[name][rep] = obs
    numerator, denominator = Fraction(0), 0
    for name in TRAINING_CASES:
        if set(times[name]) != set(range(7)) or set(hist[name]) != {0, 1} or hist[name][0] != hist[name][1]:
            raise ValueError("incomplete historical training cell")
        row = hist[name][0]
        visits = row["fallback_visits"]
        if visits <= 0:
            raise ValueError("historical cell lacked fallback work")
        # Fraction(float) preserves the exact archived binary64 heap estimate.
        numerator += visits * (median(times[name].values()) - Fraction(row["forecast_ns"]))
        denominator += visits * visits
    return numerator / denominator


def reprice(row):
    if row["executable_sha256"] != RESIDUE_ELF or row["solver"] != "residue" or row["state"] != "priced":
        raise ValueError("requires a complete registered residue histogram")
    visits = row["fallback_visits"]
    return dict(solver="residue", executable_sha256=RESIDUE_ELF, authority="diagnostic_only",
                state="priced", reference=row["reference"], forecast_method="residue_fitted_fallback",
                forecast_ns=row["forecast_ns"] + float(SLOPE) * visits, heap_forecast_ns=row["forecast_ns"],
                transfer_forecast_ns=row["transfer_forecast_ns"], hot_site=row["hot_site"], hot_visits=row["hot_visits"],
                fallback_site=row["fallback_site"], fallback_visits=visits, ns_per_fallback_visit=float(SLOPE),
                training_archive_sha256=PRIMARY_SHA, previous_model_sha256=previous.MODEL_SHA256,
                observer_sha256=row["observer_sha256"], cpuid_profile=row["cpuid_profile"])


def predict(model, sites):
    return reprice(previous.predict(model, RESIDUE_ELF, sites))


def measure(model, executable, registered_files, input_stream):
    # Bind this narrower diagnostic to an immutable private copy before the
    # three-ELF launcher sees it. Even a replaced file cannot route to another solver.
    with tempfile.TemporaryDirectory() as temp:
        submission = Path(temp) / "residue"
        old_operator.copy_checked(executable, submission, RESIDUE_ELF, "residue executable")
        row, ins, outs = old_operator.measure(model, submission, registered_files, input_stream)
    return reprice(row), ins, outs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--registered-files", type=Path, required=True)
    parser.add_argument("--stdin", type=argparse.FileType("rb"), required=True, metavar="FILE", help="input, or - for stdin")
    args = parser.parse_args()
    try:
        result, ins, outs = measure(load_model(), args.executable, args.registered_files, args.stdin)
        print(json.dumps(dict(result, stdin_sha256=ins, stdout_sha256=outs), sort_keys=True, allow_nan=False))
    except (ValueError, OSError, AssertionError) as exc:
        parser.exit(2, f"cannot estimate residue CPU: {exc or 'invalid measurement evidence'}\n")
