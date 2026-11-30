"""Run the calibrated frontier executable once and estimate its reference CPU from two loop counts."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.contest_loop_clock.guest import parse_histogram
from experiments.frontier_fill_clock.score import FRONTIER_ELF, PREVIOUS, REGISTRATION, RESULTS, calibration, checked, interpolate


def copy_checked(source, target, expected, name):
    target.parent.mkdir(parents=True, exist_ok=True)
    # Only the verified private copy is loaded by the child.
    shutil.copyfile(source, target)
    with target.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"registered file does not match: {name}")
    target.chmod(0o700)


def install_registered_files(source, destination, *, include_histogram=True):
    registration = checked(PREVIOUS / "registration.json", REGISTRATION)
    for file in registration["files"]:
        name = file["file"]
        runtime_or_elf = name.startswith("runtime/dynamorio/") or name == "bin/frontier"
        if runtime_or_elf or (include_histogram and name == "profile/libloop_profile.so"):
            copy_checked(source / name, destination / name, file["sha256"], name)


def profile_input(root, input_stream, client, parse):
    input_hash = sha256()
    with (root / "stdin").open("w+b") as data:
        for block in iter(lambda: input_stream.read(65536), b""):
            input_hash.update(block)
            data.write(block)
        data.seek(0)
        dr = root / "runtime/dynamorio"
        report = root / "histogram.json"
        cmd = ["setarch", "x86_64", "-R", dr / "bin64/drrun", "-quiet", "-root", dr, "-disable_traces",
               "-vm_size", "32M", "-vmheap_size", "32M", "-c", client, "-out", report, "--", root / "bin/frontier"]
        with subprocess.Popen(cmd, stdin=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=root, env={"PATH": os.defpath, "LC_ALL": "C"}) as child:
            try:
                stdout, stderr = child.communicate(timeout=120)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise ValueError("frontier profile exceeded the 120-second wall guard") from None
            if child.returncode or stderr or not re.fullmatch(rb"(?:-1|0|[1-9][0-9]*)\n", stdout):
                detail = stderr.decode(errors="replace").strip()
                raise ValueError(f"frontier profile failed (exit {child.returncode}): {detail[:400]}")
            measured = parse(report.read_bytes(), child.pid)
    return input_hash.hexdigest(), sha256(stdout).hexdigest(), measured


def baseline(model, stdin_sha, stdout_sha, h, f):
    startup = interpolate(model["knots"], "fill_visits", f)
    return dict(authority="diagnostic_only", reference="AMD Milan, single hardware thread",
                executable_sha256=FRONTIER_ELF, stdin_sha256=stdin_sha,
                stdout_sha256=stdout_sha, queue_site=int(model["queue_site"]), queue_visits=h,
                fill_site=int(model["fill_site"]), fill_visits=f, calibration_results_sha256=RESULTS,
                runtime_registration_sha256=REGISTRATION,
                fill_support=[int(model["knots"][0]["fill_visits"]), int(model["knots"][-1]["fill_visits"])],
                state="outside_fill_range" if startup is None else "priced",
                forecast_ns=None if startup is None else startup + h * model["ns_per_queue_visit"])


def estimate(source, input_stream, *, bounds_comparison=False):
    if not __debug__:
        raise ValueError("enable Python assertions to validate the registered profile and calibration")
    if bounds_comparison:
        from experiments.frontier_locality_clock import score as locality
        model = locality.calibration()
    else:
        model = calibration()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        install_registered_files(source, root)
        stdin_sha, stdout_sha, sites = profile_input(root, input_stream, root / "profile/libloop_profile.so", parse_histogram)
    q, f = sites.get(model["queue_site"], 0), sites.get(model["fill_site"], 0)
    result = baseline(model, stdin_sha, stdout_sha, q, f)
    if bounds_comparison:
        reads = sites.get(locality.ELIGIBLE, 0)
        if reads > q:
            raise ValueError("eligible visits exceed queue visits")
        rejected = q - reads
        rates = model["prices"]["bounds_rejections"]
        startup = interpolate(model["knots"], "fill_visits", f)
        bound = None if startup is None else startup + sum((rates["queue"] * q, rates["rejections"] * rejected))
        result.update(eligible_site=int(locality.ELIGIBLE), eligible_visits=reads, bounds_rejections=rejected,
                      comparison_forecasts_ns={"bounds_rejections": bound}, comparison_historical_features_sha256=locality.FEATURE_SHA)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registered-files", type=Path, required=True, metavar="DIR",
                        help="directory with the six registered runtime, client and executable files")
    parser.add_argument("--stdin", type=argparse.FileType("rb"), required=True, metavar="FILE",
                        help="contest input file, or - for standard input")
    parser.add_argument("--bounds-comparison", action="store_true",
                        help="also estimate rejected-neighbor cost from the existing branch histogram")
    args = parser.parse_args()
    try:
        result = estimate(args.registered_files, args.stdin, bounds_comparison=args.bounds_comparison)
    except (ValueError, OSError, AssertionError) as exc:
        parser.exit(2, f"cannot estimate input: {exc or 'invalid measurement evidence'}\n")
    print(json.dumps(result, allow_nan=False, sort_keys=True))
