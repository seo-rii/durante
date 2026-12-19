#!/usr/bin/env python3
"""Partition Rust instruction drift at the first blocking read of stdin."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.locality.benchmark import CLIENT, ENGINE, PAGE, collect, compare_page, sha
from experiments.locality.native_panel import check, registrations, unpack

CASES = ("atlas-s-10-deadline-pruning-32", "atlas-s-11-interval-union-length-32",
         "atlas-s-13-zero-one-toll-path-32")


def paused(child, page):
    # A pipe with no data holds this task in read(0, ...) or readv(0, ...).
    # The ordinary clock flushes before app syscalls, including blocking I/O.
    root = Path("/proc") / str(child.pid)
    deadline = time.monotonic() + 60
    while child.poll() is None and time.monotonic() < deadline:
        call = (root / "syscall").read_text().split()
        if len(call) > 2 and call[0] in ("0", "19") and int(call[1], 16) == 0:
            count = None
            if page is not None:
                ready, invalid, count, _, _, overflow = PAGE.unpack(page.read_bytes())
                check((ready, invalid, overflow) == (1, 0, 0) and count > 0, "invalid work at stdin")
            # Only map counts and lengths are recorded.
            maps = (root / "maps").read_bytes()
            return count, maps.count(b"\n"), len(maps)
        time.sleep(.01)
    raise ValueError("no blocking read of stdin")


def measure(name, case, drrun, client, *, clock=True, stop=False, one_page=False, env=None):
    with tempfile.TemporaryDirectory() as tmp:
        records, page = Path(tmp) / "records", Path(tmp) / "live"
        records.mkdir()
        cmd = [drrun, *ENGINE, "-c", client, "-outdir", records, *CLIENT]
        if clock:
            page.write_bytes(bytes(PAGE.size))
            cmd.extend(["-live_work_v1", page])
        with subprocess.Popen([*cmd, "--", case.binary], stdout=subprocess.PIPE, stdin=subprocess.PIPE, env=env,
                              start_new_session=True) as child:
            try:
                before, maps, size = paused(child, page if clock else None)
                if stop:
                    # Leave stdin open. Closing it would unblock the read
                    # and continue into the solver.
                    child.terminate()
                    child.wait(timeout=30)
                    check(child.returncode == -signal.SIGTERM, "unexpected prefix exit")
                    record, = records.iterdir()
                    start, end = map(json.loads, record.read_bytes().splitlines())
                    check(start["event"] == "start" and end["event"] == "end"
                          and end["pid"] == start["pid"] == child.pid and end["signals_observed"] == 1
                          and end["valid"] is False and end["quality"] == "signals_observed"
                          and end["app_exit_seen"] is False and end["accounting_error"] is False
                          and (not clock or before == end["instructions"]), "wrong interrupted prefix")
                    # An invalid segment is only a prefix probe. It must
                    # never reach the estimator or a judge.
                    return dict(prefix=end["instructions"], mappings=maps, map_bytes=size)
                if one_page:
                    # Limit the amount of stdin available at once. A larger
                    # pipe can merge successive writes differently as the
                    # reader and writer trade the CPU. Keep stream semantics
                    # so even small reads preserve the entire input.
                    check(fcntl.fcntl(child.stdin, fcntl.F_SETPIPE_SZ, 4096) == 4096, "unexpected pipe size")
                out, _ = child.communicate(case.stdin, timeout=120)
            except BaseException:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGKILL)
                raise
        check(child.returncode == 0 and sha(out) == case.stdout_sha256, name + ": wrong result")
        report = compare_page(name, page, records, child.pid) if clock else collect(records, child.pid)
        check(report["valid"] and report["complete"] and report["quality"] == "uninterrupted"
              and report["instructions"] > (before or 0),
              name + ": invalid suffix")
        if not clock:
            return dict(instructions=report["instructions"], mappings=maps, map_bytes=size)
        return dict(before=before, after=report["instructions"] - before, mappings=maps, map_bytes=size)


def check_runs(rows):
    if len(rows) != 6 * len(CASES):
        raise ValueError("incomplete startup study")
    for name in CASES:
        selected = [r for r in rows if r["case"] == name]
        for arm in ("v14", "v15"):
            runs = [r for r in selected if r["arm"] == arm]
            check([r["padding"] for r in runs] == [0, 24, 0], "missing path control")
            check(runs[0] == runs[2], "unchanged path did not repeat")
        check(len({r["after"] for r in selected}) == 1, name + ": post-read work drifted")


def clock_probe(args):
    """One input per expanded solver, with and without the live page."""
    from experiments.locality import cost, independent, revision

    identity = revision.engine()
    panel = registrations(args, "expanded")
    cases = {}
    for row in cost.selected(identity["client"], expanded=True)[1]:
        cases.setdefault(row["binary_sha256"], row["case"])
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clients = {"v14": work / "v14.so", "v15": work / "v15.so"}
        shutil.copyfile(args.v14, clients["v14"])
        shutil.copyfile(args.client, clients["v15"])
        independent.verify_installation(args, clients, identity)
        for binary, name in cases.items():
            spec = panel[name]
            check(binary == spec["artifact_digests"]["Main"], "changed binary")
            case = unpack((args.expanded / (name + ".json.gz")).read_bytes(), spec, work / "Main")
            for arm, client in clients.items():
                for clock in (False, True):
                    def run(stop):
                        return measure(name, case, args.drrun, client, clock=clock, stop=stop, one_page=True)

                    first, full, last = run(True), run(False), run(True)
                    check(first == last and all(first[k] == full[k] for k in ("mappings", "map_bytes")),
                          "prefix or layout did not repeat")
                    if clock:
                        check(first["prefix"] == full["before"], "prefix differs from live page")
                        total = full["before"] + full["after"]
                    else:
                        total = full["instructions"]
                    rows.append(dict(case=name, arm=arm, clock=clock, language=spec["language"],
                                     before=first["prefix"], after=total - first["prefix"],
                                     mappings=full["mappings"], map_bytes=full["map_bytes"]))
            check(len({r["after"] for r in rows if r["case"] == name}) == 1,
                  name + ": post-read work differs between clock or client settings")
        independent.verify_installation(args, clients, identity)
    revision.write(args.output, dict(identity=identity, cpu=args.cpu, pipe_bytes=4096, rows=rows))


def revision_probe(args):
    """Compare the original and updated ordinary v15 with identical paths."""
    from experiments.locality import archive_panel, benchmark, independent, legacy_panel, revision, validation

    frozen, current = revision.engine(baseline=True), revision.engine()
    rows = []
    seen = set()
    with tempfile.TemporaryDirectory() as tmp:
        target, client = Path(tmp) / "Main", Path(tmp) / "libdurante.so"

        def compare(name, case):
            digest = sha(target.read_bytes())
            if digest in seen:
                return
            seen.add(digest)
            row = dict(case=name, binary_sha256=digest, input_sha256=sha(case.stdin))
            for key, source, expected in (("original", args.calibration, frozen),
                                          ("current", args.client, current)):
                shutil.copyfile(source, client)
                independent.verify_installation(args, {"v14": args.v14, "v15": client}, expected)
                row[key] = measure(name, case, args.drrun, client, one_page=True)
                check(row[key] == measure(name, case, args.drrun, client, one_page=True),
                      name + ": startup comparison did not repeat")
            check(row["original"]["after"] == row["current"]["after"], name + ": changed post-read work")
            rows.append(row)

        # The long inputs reuse these binaries. Only single-threaded
        # programs have a stable instruction count after the first read.
        with tarfile.open(args.transfer / "gce/native-transfer.requests.tar") as archive:
            for panel in ("expanded", "transfer", "atlas"):
                for name, spec in registrations(args, panel).items():
                    if (spec["language"] != "RUST2024" or spec["artifact_digests"]["Main"] in seen
                            or spec["problem"] == "concurrent-shard-aggregation"):
                        continue
                    packet = name + ".json.gz"
                    if panel == "transfer":
                        raw = archive.extractfile(packet).read()
                    else:
                        root = args.expanded if panel == "expanded" else args.atlas / spec["algorithm_bank"] / "wires"
                        raw = (root / packet).read_bytes()
                    compare(name, unpack(raw, spec, target))
        external = {r["case"] for r in independent.load(validation.INPUTS)[1]
                    if r["language"] == "RUST2024" and not r["problem"].startswith("thread-")}
        packets = [archive_panel.rust_panel(args.rust, name) for name in archive_panel.RUST]
        packets.extend(legacy_panel.panel_rows(getattr(args, name), name) for name in legacy_panel.PANELS)
        for group in packets:
            for spec, binary, stdin in group:
                if spec["case"] not in external or spec["binary_sha256"] in seen:
                    continue
                target.write_bytes(binary)
                target.chmod(0o700)
                compare(spec["case"], benchmark.Case(target, stdin, spec["expected_sha256"]))
    check(len(rows) == 27, f"missing startup cases, found {len(rows)}")
    revision.write(args.output, dict(original=frozen, current=current, cpu=args.cpu, pipe_bytes=4096, rows=rows))


def transfer_probe(args):
    """Compare v14 and v15 before and after stdin on every serial Rust transfer."""
    from experiments.locality import benchmark, independent, mixed_transfer, revision, size_transfer

    engine = revision.engine()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "Main"
        # Use the same two client filenames as independent.measure_pairs.
        clients = {"v14": Path(tmp) / "libdurant4.so", "v15": Path(tmp) / "libdurante.so"}
        shutil.copyfile(args.v14, clients["v14"])
        shutil.copyfile(args.client, clients["v15"])
        independent.verify_installation(args, clients, engine)
        for study, src in ((size_transfer, args), (mixed_transfer, args.mixed)):
            rows = study.validate(revision.read(study.ARCHIVE))
            serial = [r for r in rows if r["language"] == "RUST2024" and r["panel"] != "threaded"]
            for spec, binary, stdin in study.inputs(src, serial):
                target.write_bytes(binary)
                target.chmod(0o700)
                case = benchmark.Case(target, stdin, spec["expected_sha256"])
                name = spec["case"]
                row = {k: spec[k] for k in revision.JOIN}
                for arm, client in clients.items():
                    # Changing the launch environment can change Rust startup
                    # work. Use the same environment as benchmark.measure.
                    row[arm] = measure(name, case, args.drrun, client, one_page=True, env=benchmark.overhead.CHILD_ENV)
                check(row["v15"]["after"] == row["v14"]["after"]
                      and row["v15"]["before"] - row["v14"]["before"] ==
                      spec["instructions"] - spec["v14"]["instructions"], name + ": unexplained instruction drift")
                results.append(row)
        independent.verify_installation(args, clients, engine)
    check(len(results) == 40, "missing transfer probes")
    revision.write(args.output, dict(engine=engine, cpu=args.cpu, pipe_bytes=4096,
                                     child_env=benchmark.overhead.CHILD_ENV, rows=results))


def corpus_probe(args):
    """Account for changes since the first four-seed capture on every Rust input."""
    from experiments.locality import benchmark, corpus_transfer, independent, revision, transfer

    first = transfer.prior_capture(corpus_transfer)
    current = revision.read(corpus_transfer.ARCHIVE)
    old = transfer.validated_rows(corpus_transfer, first, previous=True)
    new = transfer.validated_rows(corpus_transfer, current)
    probes = []
    args.sources = args.aonohako
    clients = dict(initial=args.corpus_base, current=args.client)
    engines = dict(initial=first["meta"]["engine"], current=current["meta"]["engine"])

    def verify():
        for arm, client in clients.items():
            independent.verify_installation(args, {"v14": args.v14, "v15": client}, engines[arm])

    verify()
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "Main"
        inputs = corpus_transfer.inputs(current["reference"], args)
        for (spec, binary, stdin), a, b in zip(inputs, old, new, strict=True):
            if spec["language"] != "RUST2024":
                continue
            name = spec["case"]
            check(sha(binary) == spec["binary_sha256"] and sha(stdin) == spec["input_sha256"],
                  name + ": different corpus input")
            target.write_bytes(binary)
            target.chmod(0o700)
            case = benchmark.Case(target, stdin, spec["expected_sha256"])
            row = {k: spec[k] for k in revision.JOIN}
            for arm, client in clients.items():
                row[arm] = measure(name, case, args.drrun, client, one_page=True,
                                   env=benchmark.overhead.CHILD_ENV)
            check(row["initial"]["after"] == row["current"]["after"]
                  and row["current"]["before"] - row["initial"]["before"] == b["instructions"] - a["instructions"],
                  name + ": unexplained corpus instruction drift")
            probes.append(row)
    verify()
    check(len(probes) == 60, "missing corpus probes")
    revision.write(args.output, dict(engines=engines, cpu=args.cpu, pipe_bytes=4096,
                                     child_env=benchmark.overhead.CHILD_ENV, rows=probes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("client", "v14", "drrun", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    for arg in ("atlas", "expanded", "aonohako", "transfer", "rust", "counter", "observer", "paired", "calibration",
                "long", "blind", "mixed"):
        parser.add_argument("--" + arg, type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--corpus-base", type=Path, help="first v15 four-seed client")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose an unused output")
    extra = (args.transfer, args.rust, args.counter, args.observer, args.paired)
    packets = args.long, args.blind, args.mixed
    if args.corpus_base:
        if not args.aonohako or any((args.atlas, args.expanded, args.calibration, *extra, *packets)):
            parser.error("supply --aonohako with --corpus-base and no other panels")
    elif any(packets):
        if not all(packets) or any((args.atlas, args.expanded, args.aonohako, args.calibration, *extra)):
            parser.error("supply --long, --blind and --mixed together without other panels")
    elif args.calibration:
        if not all((args.atlas, args.expanded, args.aonohako, *extra)):
            parser.error("supply all packet roots with --calibration")
    elif (any(extra) or bool(args.atlas) == bool(args.expanded)
          or bool(args.expanded) != bool(args.aonohako)):
        parser.error("supply either --atlas alone or --expanded and --aonohako")
    os.sched_setaffinity(0, {args.cpu})
    check(int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "run with setarch -R")
    if args.corpus_base:
        return corpus_probe(args)
    if args.mixed:
        return transfer_probe(args)
    if args.calibration:
        return revision_probe(args)
    if args.expanded:
        return clock_probe(args)
    clients = {"v14": args.v14, "v15": args.client}
    rows = []
    atlas = registrations(args, "atlas")
    with tempfile.TemporaryDirectory() as tmp:
        for name in CASES:
            spec = atlas[name]
            wires = args.atlas / spec["algorithm_bank"] / "wires"
            case = unpack((wires / (name + ".json.gz")).read_bytes(), spec, Path(tmp) / "Main")
            for arm, source in clients.items():
                for size in (0, 24, 0):
                    client = Path(tmp) / ("a" * size + "libdurante.so")
                    shutil.copyfile(source, client)
                    run = measure(name, case, args.drrun, client)
                    rows.append(dict(case=name, arm=arm, padding=size, **run))
                    client.unlink()
    check_runs(rows)
    tools = dict(clients, drrun=args.drrun)
    data = dict(sha256={k: sha(v.read_bytes()) for k, v in tools.items()}, cpu=args.cpu, rows=rows)
    with args.output.open("x") as out:
        print(json.dumps(data, indent=2), file=out)


if __name__ == "__main__":
    main()
