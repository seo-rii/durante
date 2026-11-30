"""Launch a privately installed frontier client and price the original fill-interpolation estimate."""
from hashlib import file_digest, sha256
import os
import re
import shutil
import subprocess

from experiments.frontier_fill_clock.score import FRONTIER_ELF, REGISTRATION, RESULTS, interpolate


def copy_checked(source, target, expected, name):
    target.parent.mkdir(parents=True, exist_ok=True)
    # Only the verified private copy is loaded by the child.
    shutil.copyfile(source, target)
    with target.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"registered file does not match: {name}")
    target.chmod(0o700)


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
