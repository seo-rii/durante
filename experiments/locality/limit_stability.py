"""Repeat the 66 original deadline inputs or the 165 later inputs with --additional.

Use --capture once per run, twice under setarch -R and three times with ASLR.
Pass the five archives in that order to --pack. Replay uses only local archives.
Use --additional consistently for capture, packing and replay of the later inputs.
Use --capture-host once under setarch -R to check the GCC 12 build separately.
For repeat captures --packets can reuse the 391 registered worker requests.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

from . import benchmark, contest, default_model as model, revision, transfer_limits, validation
from . import deadline_holdout, envelope_holdout, margin_holdout, worker_holdout
from collect import require, uint


ARCHIVE = model.HERE / "limit-stability.json.gz"
EXTRA_ARCHIVE = model.HERE / "additional-stability.json.gz"
EXTRA_PANELS = (deadline_holdout, margin_holdout, worker_holdout, envelope_holdout)
FIXED = 2
RUNS = FIXED + 3


def contract(fixed, *, additional=False, host_build=False):
    base = transfer_limits.contract()
    if host_build:
        require(fixed, "compiler comparison needs a fixed layout")
        base["client"] = model.HOST_CLIENT
    if additional:
        del base["prior_sha256"]  # Applies only to the original transfer study.
        return dict(base, aslr_disabled=fixed, panels=[p.__name__.split(".")[-1] for p in EXTRA_PANELS],
                    reference_sha256=[p.REFERENCE for p in EXTRA_PANELS])
    return dict(base, aslr_disabled=fixed, panels=["contest", *transfer_limits.PINS],
                reference_sha256=[contest.REFERENCE, transfer_limits.REFERENCE])


def references(*, additional=False):
    # Use the pinned native receipts independently of any earlier local
    # client. They include split votes and different output oracles.
    rows = [] if additional else [{k: r[k] for k in contest.IDENTITY} for r in contest.read()]
    for panel in (EXTRA_PANELS if additional else (transfer_limits,)):
        batch = revision.read(panel.ARCHIVE)["reference"]
        require(model.fingerprint(batch) == panel.REFERENCE, "different transfer receipts")
        rows.extend(batch)
    pairs, requests = (165, 403) if additional else (66, 163)
    check_registrations(rows, pairs, requests)
    return rows


def check_registrations(rows, pairs, requests):
    """Check identity across studies before counting a receipt or an estimate twice."""
    cells = [test for row in rows for test in row["limits"]]
    receipts = {t["trial_sha256"] if "trial_sha256" in t else t["native_sha256"]
                for c in cells for t in c["trials"]}
    require(len(rows) == len({(r["binary_sha256"], r["input_sha256"]) for r in rows}) == pairs
            and len(cells) == len({c["request_sha256"] for c in cells}) == requests
            and all(len(c["trials"]) == 6 for c in cells)
            and len(receipts) == 6 * len(cells),
            "incomplete deadline registrations")


def installation(args, clients):
    # independent.verify_installation requires a fixed layout. Check the
    # same four files and affinity here, recording the actual personality.
    paths = dict(drrun=args.drrun, core=args.drrun.parent.parent / "lib64/release/libdynamorio.so",
                 client=clients["v15"], v14=clients["v14"])
    host_build = getattr(args, "capture_host", False)
    expected = revision.engine()
    if host_build:
        expected = dict(expected, client=model.HOST_CLIENT)
    require({k: benchmark.sha(path.read_bytes()) for k, path in paths.items()} == expected
            and benchmark.CLIENT == ["-rep_bytes"], "different ordinary installation")
    require(os.sched_getaffinity(0) == {args.cpu}, "CPU affinity changed")
    fixed = bool(int(Path("/proc/self/personality").read_text(), 16) & 0x40000)
    require(fixed or int(Path("/proc/sys/kernel/randomize_va_space").read_text()) in (1, 2),
            "ASLR disabled system-wide")
    machine = benchmark.overhead.host_identity(args.cpu)
    host = dict(cpu=args.cpu, timeout=args.timeout, kernel=machine["kernel"], model=machine["cpu"]["model name"])
    return contract(fixed, additional=getattr(args, "additional", False), host_build=host_build), host


def additional_inputs(rows, args):
    # Rebuild only one panel at a time. Each loader verifies its complete
    # registration before checking ELF, stdin, output and HTTP request hashes.
    args.sources = args.aonohako
    for panel in EXTRA_PANELS:
        yield from panel.inputs([r for r in rows if r["panel"] in panel.PINS], args)


def capture(args, work):
    additional = getattr(args, "additional", False)
    original = references(additional=additional)
    if getattr(args, "packets", None):
        from . import worker_inputs
        inputs = worker_inputs.packets(args.packets, original, start=66 if additional else 0)
    elif additional:
        inputs = additional_inputs(original, args)
    else:
        earlier = contest.registered(args.aonohako, args.payload)
        require(contest.reference([r for r, _, _ in earlier]) == contest.REFERENCE, "different contest inputs")
        inputs = earlier + transfer_limits.registered(args.aonohako, args.shared, args.dc)
    clients = {"v15": work / "libdurante.so", "v14": args.v14}
    shutil.copyfile(args.client, clients["v15"])
    os.sched_setaffinity(0, {args.cpu})
    meta, host = installation(args, clients)
    # measure checks ELF, stdin and stdout against the registration, and the
    # live page against the complete, uninterrupted report for each program.
    rows = revision.measure(args, work, clients, inputs)
    require(installation(args, clients) == (meta, host), "installation or host changed")
    data = dict(meta=meta, host=host, observations=rows, observations_sha256=model.fingerprint(rows))
    validate_run(data, original, meta["aslr_disabled"], additional=additional,
                 host_build=getattr(args, "capture_host", False))
    return data


def validate_run(data, original, fixed, *, additional=False, host_build=False):
    expected = contract(fixed, additional=additional, host_build=host_build)
    require(set(data) == {"meta", "host", "observations", "observations_sha256"}
            and model.fingerprint(data["meta"]) == model.fingerprint(expected),
            "different capture contract or layout")
    host = data["host"]
    require(set(host) == {"cpu", "timeout", "kernel", "model"} and uint(host["cpu"], "cpu") >= 0
            and uint(host["timeout"], "timeout") > 0
            and all(isinstance(host[k], str) and host[k] for k in ("model", "kernel")), "invalid host")
    require(model.fingerprint(data["observations"]) == data["observations_sha256"], "changed observations")
    return revision.attach(original, data["observations"])


def compare_builds(worker, host, *, additional=False):
    """Require identical raw observations before any price or rounding."""
    original = references(additional=additional)
    validate_run(worker, original, True, additional=additional)
    validate_run(host, original, True, additional=additional, host_build=True)
    for a, b in zip(worker["observations"], host["observations"], strict=True):
        require(all(a[k] == b[k] for k in a if k not in ("cpu_ns", "wall_ns")),
                "different compiler counters for " + a["case"])
    return len(original)


def pack(paths):
    captures = [revision.read(path) for path in paths]
    return dict(captures=captures, captures_sha256=model.fingerprint(captures))


def validate(data, *, additional=False):
    require(set(data) == {"captures", "captures_sha256"} and len(data["captures"]) == RUNS
            and model.fingerprint(data["captures"]) == data["captures_sha256"], "changed repeat schedule")
    captures = data["captures"]
    original = references(additional=additional)
    runs = [validate_run(c, original, i < FIXED, additional=additional) for i, c in enumerate(captures)]
    require(all(c["host"] == captures[0]["host"] for c in captures), "different host assignments")
    # Timings are part of this digest, even when every work counter repeats.
    require(len({c["observations_sha256"] for c in captures}) == RUNS, "reused capture")
    return runs


def outcomes(groups, runs):
    """Count a flip once per unanimous decision, regardless of its frequency."""
    unanimous = [(next(iter(votes)), predicted) for votes, predicted in groups if len(votes) == 1]
    per_run = [model.verdict_errors([(actual, predicted[i]) for actual, predicted in unanimous])
               for i in range(runs)]
    return dict(n=len(unanimous), split=len(groups) - len(unanimous),
                flips=sum(len(set(p)) > 1 for _, p in unanimous), per_run=per_run)


def compare(runs, cells, *, keep_limits=False):
    """Compare request verdicts and merge all votes before filtering CPU limits."""
    estimates, requests, limits = {}, [], {}
    cases = ((r, t) for r in runs[0] for t in r["limits"])
    for (row, test), repeats in zip(cases, zip(*cells, strict=True), strict=True):
        program = (row["binary_sha256"], row["input_sha256"])
        ms = test["limit_ms"]
        ns = tuple(c["predicted_ns"] for c in repeats)
        require(estimates.setdefault(program, ns) == ns and all(
            c["cell"] == test["cell"] and c["limit_ms"] == ms and c["native"] == repeats[0]["native"]
            for c in repeats), "inconsistent deadline prediction")
        # Wrong Answer is a completed execution. Keep the oracle per request,
        # then collapse AC/WA only for the CPU decision across alternate IDs.
        oracle = test["oracle_sha256"] if "oracle_sha256" in test else row["oracle_sha256"]
        output = contest.AC if row["expected_sha256"] == oracle else contest.WA
        votes = repeats[0]["native"]
        require(set(votes) <= {output, contest.TLE} and sum(votes.values()) == 6 and all(
            c["predicted"] == (contest.TLE if c["predicted_ns"] > ms * 1_000_000 else output)
            for c in repeats), "wrong oracle or deadline")
        predicted = tuple(c["predicted"] == contest.TLE for c in repeats)
        actual = {s == contest.TLE for s in votes}
        requests.append((actual, predicted))
        limits.setdefault((program, ms), (set(), predicted))[0].update(actual)

    # Show the actual crossing, once per CPU decision even when
    # several oracle variants share that limit. A split is not a flip.
    names = {(r["binary_sha256"], r["input_sha256"]): r["case"] for r in runs[0]}
    crossings = []
    unanimous = []
    for (program, ms), (votes, predicted) in limits.items():
        if len(votes) != 1:
            continue
        changed = len(set(predicted)) > 1
        if keep_limits or changed:
            record = dict(case=names[program], limit_ms=ms, native_timeout=next(iter(votes)),
                          estimates_ns=list(estimates[program]))
            if keep_limits:
                unanimous.append(record)
            if changed:
                crossings.append(record)
    same_work = same_estimate = max_ns = max_pct = 0
    for group in zip(*runs, strict=True):
        require(all(all(r[k] == group[0][k] for k in revision.JOIN) for r in group),
                "different program or input across runs")
        work = list(map(model.features, group))
        same_work += all(w == work[0] for w in work)
        ns = estimates[group[0]["binary_sha256"], group[0]["input_sha256"]]
        delta = max(ns) - min(ns)
        same_estimate += delta == 0
        max_ns = max(max_ns, delta)
        max_pct = max(max_pct, 100 * delta / ns[0])
    result = dict(n=len(estimates), runs=len(runs), same_work=same_work, same_estimate=same_estimate,
                  max_ns=max_ns, max_pct=round(max_pct, 5), requests=outcomes(requests, len(runs)),
                  distinct_cpu_limits=outcomes(list(limits.values()), len(runs)), crossings=crossings)
    if keep_limits:
        result["unanimous_predictions"] = unanimous
    return result


def decisions(rows, frozen, *, additional=False):
    if additional:
        ns = validation.times(rows, {"ordinary": frozen})["ordinary"]
        return deadline_holdout.decisions(rows, ns)
    prior = [r for r in rows if r["panel"] == "contest"]
    later = [r for r in rows if r["panel"] != "contest"]
    return contest.decisions(prior, frozen) + transfer_limits.score(later, frozen)["cells"]


def score(data, *, additional=False):
    runs = validate(data, additional=additional)
    frozen = model.read_model()
    cells = [decisions(rows, frozen, additional=additional) for rows in runs]
    return dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen), client=model.NEW_CLIENT,
                host=data["captures"][0]["host"], fixed=compare(runs[:FIXED], cells[:FIXED]),
                all=compare(runs, cells))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true", help="capture one complete panel")
    mode.add_argument("--capture-host", action="store_true", help="check the pinned GCC 12 build on fixed addresses")
    mode.add_argument("--pack", nargs=RUNS, type=Path, metavar="FILE", help="two fixed then three ASLR archives")
    parser.add_argument("--additional", action="store_true", help="use the later 165 deadline inputs")
    parser.add_argument("--archive", type=Path, help="new capture or combined archive to write, or archive to replay")
    parser.add_argument("--packets", type=Path, help="read registered worker requests instead of rebuilding inputs")
    for key in ("aonohako", "libdir", "payload", "shared", "dc", "client", "v14", "drrun"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.packets and (not (args.capture or args.capture_host)
                         or any((args.aonohako, args.libdir, args.payload, args.shared, args.dc))):
        parser.error("use --packets for capture only and omit the input source paths")
    if args.capture or args.capture_host:
        sources = args.aonohako and (args.additional or all((args.payload, args.shared, args.dc)))
        if (not all((args.packets or sources, args.client, args.v14, args.drrun, args.archive))
                or args.archive.exists() or args.timeout <= 0
                or args.cpu not in os.sched_getaffinity(0)):
            parser.error("supply all inputs and tools, a new --archive, available CPU and positive timeout")
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args, Path(tmp))
        revision.write(args.archive, data)
        return
    archive = args.archive or (EXTRA_ARCHIVE if args.additional else ARCHIVE)
    data = pack(args.pack) if args.pack else revision.read(archive)
    result = score(data, additional=args.additional)
    if args.pack:
        revision.write(archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
