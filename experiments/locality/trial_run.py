"""Measure trusted Linux x86-64 executables once per input with one verified diagnostic client.

Local diagnostics only. The target runs with your user's privileges.
"""
import argparse
from fractions import Fraction
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

from . import benchmark, default_model as model, trial_meter as trial
from .worker_clock import WORKER, estimate
from collect import require, uint

MAX_ANSWER = 2 << 20

# An additional measured build of the same engine ABI (Durante #199).
# Never replace the historical core identity in the frozen price model.
BACKPORT_CORE = model.R1_CORE
BACKPORT_MANIFEST = "77af79e83a4ffc22f5d44901f23dac7a95baae2d5f492a7ecfcaa29a911dd0c3"
BACKPORT_DISPATCH = "d7fbf65bfae295f2a969db7454c08901411da5b8564b4c1a5dcb751dfaf50b69"
BACKPORT_WARM_ROWS = "cf10a6b0008b7e1ed6817dadcdc75ce68089e3ac9a852fffdc5a12e670463f68"
BACKPORT_LOOP_ROWS = "28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a"
BACKPORT_STRIDE = "749a740abc9df3edc5ed89624f13e0cf87eb6f7c09235725321a8bc894fa1bcb"
BACKPORT_REMAP = "59f967865167f10659d010cd15df4a0f3b775aaf6322b4e8e274110ff3b78a11"
BACKPORT_GUARD = "c1bb67b2040332278e592d20bb5b7dc4304f26e4f428f7e448235d87002e3039"

# Retain the historical affine baseline for offline experiment replays.
WORKER_RATE = Fraction(16_689_000, 14_456_807)
WORKER_STARTUP_NS = Fraction(9_660_004_738_375, 14_456_807)


def uses_backport(candidate):
    return candidate in (BACKPORT_DISPATCH, BACKPORT_WARM_ROWS, BACKPORT_LOOP_ROWS, BACKPORT_STRIDE,
                         BACKPORT_REMAP, BACKPORT_GUARD)


def check_client(digest):
    require(uses_backport(digest) or digest in (trial.WRITEBACK, trial.INDEXED, trial.SHORT, trial.DISPATCH),
            "unexpected diagnostic client")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_core(drrun, engine, candidate):
    root = drrun.parent.parent
    require(digest(drrun) == engine["drrun"], "unexpected DynamoRIO runtime")
    core = digest(root / "lib64/release/libdynamorio.so")
    if uses_backport(candidate):
        marker = root / ".durante-runtime.json"
        require(core == BACKPORT_CORE and marker.is_file() and digest(marker) == BACKPORT_MANIFEST,
                "unexpected DynamoRIO core or runtime manifest")
    else:
        require(core == engine["core"], "unexpected DynamoRIO runtime for this client")
    return core


def check_elf(path):
    require(path.is_file() and os.access(path, os.X_OK), "expected an executable file")
    with path.open("rb") as stream:
        header = stream.read(64)
    # Accept ET_EXEC and PIE. This checks the target architecture only.
    require(len(header) == 64 and header.startswith(b"\x7fELF\x02\x01\x01")
            and struct.unpack_from("<HHI", header, 16) in ((2, 62, 1), (3, 62, 1)),
            "expected a little-endian x86-64 ELF executable")


def simulate(row, frozen, limit_ms, *, candidate=trial.WRITEBACK):
    check_client(candidate)
    require(row["activity"]["version"] == 2 and "rep_locality" in row, "incomplete diagnostic measurement")
    work = model.features(row)
    ns = model.estimate_ns(work, frozen)
    projected = WORKER(ns, work, frozen)
    result = dict(authority="diagnostic_only", trusted_verdict_eligible=False, installation_matched=False,
                  candidate=candidate, model_sha256=model.FROZEN_SHA256,
                  worker_projection=estimate(projected, limit_ms), **estimate(ns, limit_ms))
    if limit_ms is not None:
        result["limit_ms"] = limit_ms
    return result


def read_case(path, expected):
    with Path(expected).open("rb") as stream:
        output = stream.read(MAX_ANSWER + 1)
    require(len(output) <= MAX_ANSWER, "expected output exceeds capture limit")
    stdin = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    return stdin, benchmark.sha(output), max(1, len(output))


def measure(elf, drrun, client, binary, timer, frozen, limit_ms, cpu, paths, prepared=None, *,
            candidate, core, prlimit=None, first=False):
    stdin, answer, limit = prepared if prepared is not None else read_case(*paths)
    case = benchmark.Case(elf, stdin, answer)
    if not first:
        require(digest(elf) == binary, "executable changed between measurements")
    row = benchmark.measure("local", case, "v15", drrun, {"v15": client}, True,
                            timer=timer, prlimit=prlimit, include_usage=True, stdout_limit=limit)
    require(digest(elf) == binary, "executable changed during measurement")
    return report(row, frozen, limit_ms, cpu, binary, case, timer, candidate, core, prlimit)


def worker(capture, cpu, paths, prepared):
    # Only a dedicated single-threaded process may own the guest's children.
    os.sched_setaffinity(0, {cpu})
    with trial.timer_owner():
        return capture(cpu, paths, prepared)


def parallel(captures, cpus, cases):
    from collections import deque
    from concurrent.futures import FIRST_COMPLETED, wait
    from concurrent.futures.process import BrokenProcessPool, ProcessPoolExecutor
    from multiprocessing import get_context

    # Fork from the single-threaded CLI before the executor starts its
    # manager thread. Workers read files locally and own their children.
    active, ready, idle = {}, {}, deque(cpus)
    head, cursor, end = 0, 0, len(captures) * len(cases)
    try:
        with ProcessPoolExecutor(len(cpus), mp_context=get_context("fork")) as pool:
            while head < end:
                # Keep at most two rounds outstanding, including buffered
                # results. Assign the next file to any free CPU. Alternating
                # slow and fast cases need not queue behind a single guest.
                while idle and cursor < min(end, head + 2 * len(cpus)):
                    # Keep one queue across binaries without copying their case lists.
                    target, index = divmod(cursor, len(cases))
                    paths = cases[index]
                    pipe = paths[0] == "-"
                    if pipe and cursor != head:
                        break  # Do not consume or pass a pending stdin case.
                    prepared = read_case(*paths) if pipe else None
                    cpu = idle.popleft()
                    active[pool.submit(worker, captures[target], cpu, paths, prepared)] = cursor, cpu
                    cursor += 1
                completed, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in completed:
                    i, cpu = active.pop(future)
                    idle.append(cpu)
                    ready[i] = future
                    if future.exception() is not None:
                        end = min(end, i + 1)
                while head in ready:
                    yield ready.pop(head).result()
                    head += 1
    except BrokenProcessPool as error:
        raise ValueError("measurement worker exited unexpectedly") from error


def run(args):
    targets = (args.elf, *getattr(args, "also_elf", ()))
    require(args.case and len(targets) * sum(path == "-" for path, _ in args.case) <= 1,
            "supply cases and use standard input at most once")
    jobs = getattr(args, "jobs", 1)
    require(type(jobs) is int and jobs > 0, "expected a positive job count")
    frozen = model.read_model()
    drrun, client = (p.resolve(strict=True) for p in (args.drrun, args.client))
    candidate = digest(client)
    check_client(candidate)
    core = verified_core(drrun, frozen["engine"], candidate)
    require(not int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "enable ASLR")
    previous = os.sched_getaffinity(0)
    cpus = sorted(previous)[:min(jobs, len(targets) * len(args.case))]
    timer = None
    if args.timer is not None:
        timer = args.timer.resolve(strict=True)
        require(digest(timer) == trial.TIMER_BINARY, "unexpected child timer")
    prlimit = benchmark.verified_prlimit() if timer is None else None
    # Bind every executable before launching the first guest. A preceding
    # run must not be able to substitute another executable in the batch.
    captures = []
    for path in targets:
        elf = path.resolve(strict=True)
        check_elf(elf)
        captures.append(partial(measure, elf, drrun, client, digest(elf), timer, frozen, args.limit_ms,
                                candidate=candidate, core=core, prlimit=prlimit))
    if len(cpus) > 1:
        yield from parallel(captures, cpus, args.case)
        return
    cpu, = cpus
    with trial.timer_owner():
        try:
            os.sched_setaffinity(0, {cpu})
            for capture in captures:
                for index, paths in enumerate(args.case):
                    yield capture(cpu, paths, first=len(captures) == 1 and index == 0)
        finally:
            os.sched_setaffinity(0, previous)


def report(row, frozen, limit_ms, cpu, binary, case, timer, candidate, core, prlimit=None):
    result = simulate(row, frozen, limit_ms, candidate=candidate)
    # The projected counters have no worker installation identity. Keep
    # them separate from the host's cost of running the instrumented ELF.
    cost = {k: row[k] for k in ("cpu_ns", "wall_ns", "user_us", "system_us", "peak_kib")}
    cost["launcher"] = "child_timer" if timer is not None else "direct"
    counters = {k: row[k] for k in ("instructions", "locality", "activity", "rep_locality",
                                    "movs_bytes", "stos_bytes", "movs_entries", "stos_entries")}
    return dict(result, cpu=cpu, metered=cost, counters=counters,
                sha256=dict(elf=binary, stdin=benchmark.sha(case.stdin), stdout=case.stdout_sha256,
                            drrun=frozen["engine"]["drrun"], core=core,
                            timer=trial.TIMER_BINARY if timer is not None else None,
                            prlimit=benchmark.PRLIMIT_SHA256 if prlimit is not None else None))


def positive_ms(value):
    if not value.isascii() or not value.isdecimal() or not uint(int(value), "limit"):
        raise argparse.ArgumentTypeError("expected positive integer milliseconds")
    return int(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for label in ("drrun", "client", "elf"):
        parser.add_argument("--" + label, type=Path, required=True)
    parser.add_argument("--also-elf", type=Path, action="append", default=[], metavar="ELF",
                        help="measure another trusted executable on all the same files, repeat as needed")
    parser.add_argument("--case", nargs=2, action="append", required=True, metavar=("INPUT", "EXPECTED"),
                        help="input file (or -) and expected stdout file, repeat for additional cases")
    parser.add_argument("--timer", type=Path, help="use the verified 5-second child timer for benchmarks")
    parser.add_argument("--jobs", type=int, default=1, metavar="N",
                        help="measure up to N independent cases on distinct allowed CPUs (default 1)")
    parser.add_argument("--limit-ms", type=positive_ms, help="compare the estimate with this CPU limit")
    args = parser.parse_args()
    try:
        for result in run(args):
            print(json.dumps(result, separators=(",", ":"), allow_nan=False), flush=True)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
