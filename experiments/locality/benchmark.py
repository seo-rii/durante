#!/usr/bin/env python3
"""Compare native, v14 and v15 child CPU and work on fixed locality controls.

Supply the two registered archives to include all 21 successor comparisons.
Timings are observations only.
"""
import argparse
from contextlib import nullcontext
from functools import cache
import hashlib
import json
from math import ceil
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS = ROOT / "experiments"
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from collect import collect
from experiments import overhead
from experiments.tls_live_entry.bench import ENGINE
from live_work_client import PAGE, compare_page

# Ordinary Session.WrapWithWorkClock with no time policy, feature ban,
# dispatch change, virtual CPUID, latency bound or memory instrumentation.
CLIENT = ["-rep_bytes"]
ARMS = ("native", "v14", "v15")
SOLVERS = ("pointer", "binary_lifting", "cycles", "block_jumps", "rolling", "walk1", "walk4")
PRLIMIT = Path("/usr/bin/prlimit")
PRLIMIT_SHA256 = "c8c5b515524d968b1296d062028a1eaf5eaf5d3c9d090a9db4824dc2f0845e71"


class Case(NamedTuple):
    binary: Path
    stdin: bytes
    stdout_sha256: str
    instructions: int | None = None


def sha(data):
    return hashlib.sha256(data).hexdigest()


@cache
def verified_prlimit():
    """Check the optional system executable once before starting a capture batch."""
    try:
        if PRLIMIT.is_file() and os.access(PRLIMIT, os.X_OK) and sha(PRLIMIT.read_bytes()) == PRLIMIT_SHA256:
            return PRLIMIT
    except OSError:
        pass
    return None


def _direct(command, timeout, *, stdin=subprocess.DEVNULL, stdout_limit=None, prlimit=None):
    if prlimit is None:
        return overhead.run_timed(command, timeout=timeout, stdin=stdin, stdout_limit=stdout_limit)
    if prlimit != verified_prlimit():
        raise ValueError("unexpected prlimit executable")
    # Match overhead.child_limits while preserving the registered timer
    # source. prlimit sets both bounds and execs in place, keeping the
    # original PID and process group. Its startup counts in direct wait4.
    args = [prlimit, "--core=0", f"--fsize={1 << 20}", f"--as={1 << 30}",
            f"--cpu={ceil(timeout) + 1}", "--", *command]
    return overhead._run_child(args, timeout, stdin, page_faults=False, before_exec=None, stdout_limit=stdout_limit)


def controls(work, short=False):
    source = EXPERIMENTS / "dependency_pairs/followup/locality.S"
    manifest = EXPERIMENTS / "results/gce-dependency-pairs/followup/fixtures.json"
    rows = {r["workload_id"]: r for r in json.loads(manifest.read_bytes())["cases"]}
    if short:
        from experiments.dependency_pairs.followup import locality as control

        # Same 16 MiB table, loop bodies and initial positions. Fewer
        # traversals, with the checksum and instruction oracle recomputed.
        original = control.OPERATIONS
        try:
            control.OPERATIONS = 3 * control.ENTRIES
            for spec in control.build(work):
                name = spec["workload_id"]
                for key in ("source_sha256", "init_code_sha256", "hot_code_sha256"):
                    if spec[key] != rows[name][key]:
                        raise ValueError(f"{name}: different assembly control")
                yield name, Case(work / name / "Main", b"", spec["expected_sha256"], spec["expected_instructions"])
        finally:
            control.OPERATIONS = original
    else:
        yield from registered_controls(work, source, rows)
    for name, spec in overhead.FIXTURES.items():
        binary = work / name
        subprocess.run(["gcc", "-static", "-nostdlib", "-no-pie", "-Wl,--build-id=none",
                        f"-DFIXTURE={spec['define']}", EXPERIMENTS / "overhead_fixture.S", "-o", binary], check=True)
        yield name, Case(binary, b"", sha(struct.pack("<Q", spec["output"])), spec["instructions"])


def registered_controls(work, source, rows):
    for order in ("adjacent", "scattered"):
        for lanes in ("serial", "parallel"):
            name = f"load_{order}_{lanes}"
            spec = rows[name]
            binary = work / name
            subprocess.run(["gcc", *spec["gcc_defines"], "-c", source, "-o", work / "locality.o"], check=True)
            subprocess.run(["ld", "--build-id=none", "-o", binary, work / "locality.o"], check=True)
            stdout = bytes.fromhex(spec["stdout_hex"])
            if (sha(source.read_bytes()) != spec["source_sha256"] or sha(stdout) != spec["expected_sha256"]
                    or sha(binary.read_bytes()) != spec["binary_sha256"]):
                raise ValueError(f"{name}: different registered assembly control")
            yield name, Case(binary, b"", sha(stdout), spec["expected_instructions"])


def successors(work, locality, chain):
    import io
    import tarfile

    # Only run the specific binaries from the two previously frozen studies.
    for path, study, names in ((locality, "successor_locality", SOLVERS[:5]),
                               (chain, "successor_load_chain", SOLVERS[5:])):
        registration = json.loads((EXPERIMENTS / study / "registration.json").read_bytes())
        data = path.read_bytes()
        if sha(data) != registration["archive_sha256"]:
            raise ValueError(f"different {study} archive")
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for name in names:
                binary = work / name
                binary.write_bytes(archive.extractfile("bin/" + name).read())
                binary.chmod(0o700)
            if study == "successor_load_chain":
                fixtures = json.load(archive.extractfile("fixtures.json"))
                for layout in ("linear", "permuted", "holdout"):
                    stdin = archive.extractfile("inputs/" + layout).read()
                    if sha(stdin) != fixtures[layout]["stdin"]:
                        raise ValueError(f"different {layout} input")
                    for name in SOLVERS:
                        yield f"{name}_{layout}", Case(work / name, stdin, fixtures[layout]["stdout"])


def check_control(name, locality):
    if name in overhead.FIXTURES:
        if locality["serial_pairs"] or locality["parallel_pairs"]:
            raise ValueError(f"{name}: spurious load chain")
    elif name.startswith("load_"):
        _, order, bucket = name.split("_")
        other = "parallel" if bucket == "serial" else "serial"
        pairs, far = locality[bucket + "_pairs"], locality[bucket + "_far"]
        if (pairs < 1024 or locality[other + "_pairs"] or
                (far != 0 if order == "adjacent" else far * 10 < 9 * pairs)):
            raise ValueError(f"{name}: wrong load-chain classification {locality}")


def measure(name, case, arm, drrun, clients, clock, *, timeout=None, keep_entries=False, timer=None,
            include_usage=False, sample_window=None, stdout_limit=None, prlimit=None):
    if timer is not None and prlimit is not None:
        raise ValueError("the child timer sets its own limits")
    if timeout is None:
        timeout = 5 if timer is not None else 180
    if timer is not None and not 10 <= round(timeout * 1000) <= 5000:
        from .trial_meter import LONG_BINARY
        if timeout != 60 or sha(Path(timer).read_bytes()) != LONG_BINARY:
            raise ValueError("child timer requires 10–5000 ms or the registered 60-second timer")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        records, live = work / "records", work / "live"
        command = []
        if arm == "engine":
            if clock:
                raise ValueError("a live clock requires a client")
            command = [drrun, *ENGINE, "--"]
        elif arm != "native":
            records.mkdir()
            command = [drrun, *ENGINE, "-c", clients[arm], "-outdir", records, *CLIENT]
            if clock:
                live.write_bytes(bytes(PAGE.size))
                command.extend(["-live_work_v1", live])
            command.append("--")
        with tempfile.TemporaryFile() as stdin:
            stdin.write(case.stdin)
            stdin.seek(0)
            # Bounded wait4 measures one child, including launch and report writes.
            if timer is None:
                run = _direct([*command, case.binary], timeout, stdin=stdin, stdout_limit=stdout_limit,
                              prlimit=prlimit)
            else:
                # Charge only the executable, independently of Python's resident inputs.
                with sample_window if sample_window is not None else nullcontext():
                    run = overhead.run_sample(timer, work / "usage", [*command, case.binary], timeout,
                                              stdin=stdin, stdout_limit=stdout_limit)
        error = overhead.process_error(run)
        if error or sha(run["stdout"]) != case.stdout_sha256:
            raise ValueError(f"{name}/{arm}: {error or 'wrong stdout'} (exit {run['exit_code']}, "
                             f"stderr {run['stderr'][-300:]!r})")
        row = {"case": name, "arm": arm, "cpu_ns": round(run["metrics"]["cpu_seconds"] * 1e9),
               "wall_ns": round(run["metrics"]["wall_seconds"] * 1e9)}
        if timer is not None or include_usage:
            m = run["metrics"]
            row.update(user_us=round(m["user_seconds"] * 1e6), system_us=round(m["system_seconds"] * 1e6),
                       peak_kib=m["peak_rss_kib"])
        if arm in ("native", "engine"):
            return row
        report = (compare_page(name, live, records, run["pid"]) if clock else collect(records, run["pid"]))
        if (not report.get("complete") or not report.get("valid") or report["quality"] != "uninterrupted"
                or "cpuid_profile" in report or report["rep_telemetry_status"] != "movs_stos_only"):
            raise ValueError(f"{name}/{arm}: ineligible report {report.get('reason')}")
        if case.instructions is not None and report["instructions"] != case.instructions:
            raise ValueError(f"{name}/{arm}: expected {case.instructions} instructions, got {report['instructions']}")
        if name in overhead.FIXTURES:
            error = overhead.measurement_error(report, name, "counter_rep_on")
            if error:
                raise ValueError(f"{name}/{arm}: {error}")
        rep = report["rep_breakdown"]
        if case.instructions is not None:
            expected = 128 * 65536 if name == "rep" else 0
            if (rep["movs_bytes"], rep["stos_bytes"]) != (expected, expected):
                raise ValueError(f"{name}/{arm}: different REP byte totals")
        row.update(instructions=report["instructions"], movs_bytes=rep["movs_bytes"], stos_bytes=rep["stos_bytes"])
        if keep_entries or "rep_locality" in report:
            row.update(movs_entries=rep["movs_entries"], stos_entries=rep["stos_entries"])
        if arm == "v15":
            for field, versions in (("locality", (1,)), ("activity", (1, 2))):
                if report.get(field, {}).get("version") not in versions:
                    raise ValueError(f"{name}: missing v15 {field}")
                row[field] = report[field]
            if "rep_locality" in report:
                row["rep_locality"] = report["rep_locality"]
            check_control(name, row["locality"])
        elif "locality" in report or "activity" in report or "rep_locality" in report:
            raise ValueError(f"{name}: unexpected samples from v14")
        return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("drrun", "v14", "v15", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--successors", nargs=2, type=Path, metavar=("LOCALITY", "CHAIN"))
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--no-clock", action="store_true", help="measure without the live page")
    parser.add_argument("--short", action="store_true", help="three traversals in the assembly controls")
    args = parser.parse_args()
    if args.output.exists() or args.cpu not in os.sched_getaffinity(0):
        parser.error("use a new output path and a CPU in the current affinity mask")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clients = {arm: work / f"{arm}.so" for arm in ("v14", "v15")}
        for arm, path in clients.items():
            shutil.copyfile(getattr(args, arm), path)
        cases = dict(controls(work, args.short))
        if args.successors:
            cases.update(successors(work, *args.successors))
        tools = {"drrun": args.drrun, **clients}
        host = overhead.host_identity(args.cpu)
        meta = {"cpu": args.cpu, "model": host["cpu"]["model name"], "kernel": host["kernel"],
                "client_options": CLIENT, "aslr_disabled": bool(int(Path("/proc/self/personality").read_text(), 16) & 0x40000),
                "repeats": args.repeats, "clock": not args.no_clock, "short": args.short,
                "successor": "registered" if args.successors else "omitted",
                "sha256": {k: sha(v.read_bytes()) for k, v in tools.items()}}
        identities = {k: {"binary": sha(v.binary.read_bytes()), "stdin": sha(v.stdin), "stdout": v.stdout_sha256}
                      for k, v in cases.items()}
        os.sched_setaffinity(0, {args.cpu})
        rows = []
        for repeat in range(args.repeats):
            for index, (name, case) in enumerate(cases.items()):
                shift = (repeat + index) % len(ARMS)
                for arm in ARMS[shift:] + ARMS[:shift]:
                    row = measure(name, case, arm, args.drrun, clients, not args.no_clock)
                    rows.append(dict(repeat=repeat, **row))
        with args.output.open("x") as output:
            json.dump({"meta": meta, "cases": identities, "rows": rows}, output, separators=(",", ":"))
            output.write("\n")


if __name__ == "__main__":
    main()
