"""Compare the packaged OTP JIT and the official interpreter in one private UTS namespace."""
import argparse
import json
import os
from pathlib import Path
import resource
import socket
import subprocess
import tempfile

from assay import PANEL_SHA, TIMEOUT, beam_runtime, digest, measure_case, open_panel, summarize

HOSTNAME = "beam-study.invalid"
FLAVORS = ("jit", "emu")
BEAM_CASES = ("beam-subset-sum-short", "beam-euler-trail-short")
NAMES = tuple(f"{flavor}-{case}" for flavor in FLAVORS for case in BEAM_CASES)


def validate(evidence, cases):
    if evidence["hostname"] != HOSTNAME or any(evidence["flavors"][f]["reported"] != f for f in FLAVORS):
        raise ValueError("unexpected hostname or active emulator flavor")
    targets = {f"{flavor}-{case}": cases[case] for flavor in FLAVORS for case in BEAM_CASES}
    return summarize(evidence, targets, NAMES)


def measure(args, root, cases):
    if socket.gethostname() != HOSTNAME:
        raise ValueError(f"run in a private UTS namespace named {HOSTNAME}")
    os.sched_setaffinity(0, {args.cpu})
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    drrun = args.sdk / "bin64/drrun"
    evidence = dict(panel_sha256=PANEL_SHA, hostname=HOSTNAME, cpu=args.cpu, flavors={},
                    drrun_sha256=digest(drrun), core_sha256=digest(args.sdk / "lib64/release/libdynamorio.so"),
                    client_sha256=digest(args.client), samples=[])
    for flavor in FLAVORS:
        # Select the packaged default JIT, or request the official interpreter.
        argv, extra, version, exe = beam_runtime(args.erlang_root, root, "emu" if flavor == "emu" else None)
        env = {**os.environ, **extra, "ERL_CRASH_DUMP": "/dev/null"}
        probe = [*version[:-1], 'io:format("~p~n",[erlang:system_info(emu_flavor)]),halt().']
        reported = subprocess.check_output(probe, env=env, text=True, timeout=TIMEOUT).strip()
        if reported != flavor:
            raise ValueError(f"requested {flavor}, OTP reports {reported}")
        evidence["flavors"][flavor] = dict(reported=reported, executable_sha256=digest(exe),
                                           launcher_sha256=digest(argv[0]))
        for case in BEAM_CASES:
            data = (root / cases[case]["input"]).read_bytes()
            evidence["samples"].extend(measure_case(f"{flavor}-{case}", root, argv, env, data,
                                                    drrun, args.client))
    return evidence


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--panel", required=True, type=Path)
    cli.add_argument("--evidence", required=True, type=Path)
    cli.add_argument("--measure", action="store_true")
    for name in ("sdk", "client", "erlang-root"):
        cli.add_argument("--" + name, type=lambda p: Path(p).resolve())
    cli.add_argument("--cpu", type=int)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = open_panel(args.panel, root)
        if args.measure:
            if args.cpu is None or not all((args.sdk, args.client, args.erlang_root)):
                cli.error("measurement requires CPU, SDK, client and OTP root with both emulator flavors")
            with args.evidence.open("x") as f:
                evidence = measure(args, root, cases)
                json.dump(evidence, f, indent=2)
                f.write("\n")
        else:
            evidence = json.loads(args.evidence.read_bytes())
        result = validate(evidence, cases)
        print(json.dumps(result, indent=2))
        return int(any(cell["failures"] for cell in result.values()))


if __name__ == "__main__":
    raise SystemExit(main())
