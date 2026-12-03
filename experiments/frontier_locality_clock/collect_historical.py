"""Reproduce the pre-existing #167 and #168 inputs' single-site locality counts."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_fill_clock import corpus as fill
from experiments.frontier_fill_clock.estimate_input import install_registered_files
from experiments.frontier_locality_clock.observation import parse_report
from experiments.frontier_locality_clock.prepare import LOCALITY_CLIENT_SHA256
from experiments.frontier_short_clock import corpus as short

REGISTRATIONS = {
    "frontier_short_clock": (short.cases, "36a206d7610d3d89abffead1476ff3066a469f33da3539d322369146632c379f"),
    "frontier_fill_clock": (fill.cases, "f79a86b57b904d695d24048e90b4e1771546bd6d0b1ac7a1cbc3780c140bef0f"),
}


def observe(root, stdin):
    report = root / "report.json"
    dr = root / "runtime/dynamorio"
    cmd = ["setarch", "x86_64", "-R", dr / "bin64/drrun", "-quiet", "-root", dr, "-disable_traces",
           "-vm_size", "32M", "-vmheap_size", "32M", "-c", root / "profile/libfrontier_locality.so",
           "-out", report, "--", root / "bin/frontier"]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=root, env={"PATH": os.defpath, "LC_ALL": "C"}) as child:
        try:
            stdout, stderr = child.communicate(input=stdin, timeout=120)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise ValueError("frontier locality probe timed out") from None
        if child.returncode or stderr:
            raise ValueError(f"locality probe exit {child.returncode}: {stderr[:400]!r}")
        counters = parse_report(report.read_bytes(), child.pid)
    report.unlink()
    return stdout, counters


def collect(registered, client):
    if not __debug__:
        raise ValueError("enable assertions for verification of historical inputs and runtime")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        install_registered_files(registered, root)
        private_client = root / "profile/libfrontier_locality.so"
        shutil.copyfile(client, private_client)
        client_sha = sha256(private_client.read_bytes()).hexdigest()
        if client_sha != LOCALITY_CLIENT_SHA256:
            raise ValueError("different registered locality client")
        private_client.chmod(0o700)
        panels = {}
        result = dict(executable_sha256=sha256((root / "bin/frontier").read_bytes()).hexdigest(),
                      client_sha256=client_sha, panels=panels)
        for panel, (cases, digest) in REGISTRATIONS.items():
            raw = (HERE.parent / panel / "registration.json").read_bytes()
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"changed historical registration: {panel}")
            registration = json.loads(raw)
            known = {case["case"]: case for case in registration["cases"]}
            rows = []
            for case in cases():
                name = case["case"]
                reference = known.pop(name)
                stdin = case["stdin"].encode()
                stdout, counts = observe(root, stdin)
                ins, outs = sha256(stdin).hexdigest(), sha256(stdout).hexdigest()
                if ins != reference["input_sha256"] or outs != reference["stdout_sha256"]:
                    raise ValueError(f"input/output hash changed: {name}")
                rows.append(dict(case=name, input_sha256=ins, stdout_sha256=outs,
                                 reads=counts["reads"], misses=counts["misses"]))
            if known:
                raise ValueError(f"incomplete historical panel: {panel}")
            panels[panel] = rows
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registered-files", type=Path, required=True)
    parser.add_argument("--client", type=Path, required=True)
    parser.add_argument("--write", action="store_true", help="write the regenerated historical manifest")
    args = parser.parse_args()
    result = json.dumps(collect(args.registered_files, args.client), indent=2, sort_keys=True) + "\n"
    output = HERE / "historical.json"
    if args.write:
        output.write_text(result, encoding="ascii")
    elif output.read_text(encoding="ascii") != result:
        parser.exit(1, "historical locality counts or identities changed\n")
    print("Verified 28 historical frontier inputs on the registered executable.")
