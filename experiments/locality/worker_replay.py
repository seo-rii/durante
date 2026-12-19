"""Check one ordinary Aonohako replay of each registered C++ and Rust input.

The worker supplies only the counters and output, never a replacement
for the historical native votes or CPU samples. Compare against a fixed
layout direct run, using the same frozen prices on both sets of counters.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import contest, corpus_transfer, default_model as model, limit_stability, long_worker
from . import observations, peer, revision, transfer, worker_inputs
from collect import require, uint


ARCHIVE = model.HERE / "worker-replay.json.gz"
REPEATS = (model.HERE / "worker-repeat.json.gz", model.HERE / "worker-third.json.gz")


def fixed():
    direct = []
    for path, additional in ((limit_stability.ARCHIVE, False), (limit_stability.EXTRA_ARCHIVE, True)):
        registration = limit_stability.references(additional=additional)
        run = revision.read(path)["captures"][0]
        direct.extend(limit_stability.validate_run(run, registration, True, additional=additional))
    limit_stability.check_registrations(direct, 231, 566)
    data = revision.read(corpus_transfer.ARCHIVE)
    seeded = transfer.validated_rows(corpus_transfer, data)
    return direct, seeded


def check_header(data, *, count=391, requests=worker_inputs.REQUESTS, expected_kernel=None):
    base = revision.read(long_worker.ARCHIVE)["meta"]
    meta = data["meta"]
    expected = {k: base[k] for k in ("model", "kernel", "runtime")}
    if expected_kernel is not None:
        expected["kernel"] = expected_kernel
    expected.update(cpu=uint(meta["cpu"], "CPU"), aslr_disabled=False, sha256={"server": base["sha256"]["server"]})
    require(set(data) == {"meta", "rows"} and model.exact_object(meta, expected),
            "different worker, host or configuration")
    hashes = [row["request_sha256"] for row in data["rows"]]
    require(len(hashes) == count and model.fingerprint(hashes) == requests,
            "different worker requests or order")


def measured_work(spec, report, cpu, wall_ms):
    # Never fill a missing worker counter from the direct run.
    work = {k: v for k, v in spec.items() if k not in revision.OBSERVED and k not in model.native.REP_FIELDS}
    # The compact measurement format records durations in nanoseconds.
    # The worker wall time only has millisecond precision.
    work.update(arm="v15", cpu_ns=cpu, wall_ns=wall_ms * 1_000_000)
    work.update({k: report[k] for k in ("instructions", "activity", "locality", "rep_locality")})
    work.update({k: report["rep_breakdown"][k] for k in model.REP_BREAKDOWN_FIELDS})
    return work


def checked_work(spec, row, frozen, *, client=model.NEW_CLIENT):
    expected = spec["expected_sha256"]
    status = contest.AC if expected == spec.get("oracle_sha256", expected) else contest.WA
    result = row["result"]
    require(set(row) == {"request_sha256", "sse_sha256", "stdout_sha256", "result"}
            and long_worker.valid_digest(row["sse_sha256"]) and row["stdout_sha256"] == expected
            and result.get("status") == status and result.get("verdict_source") == "stdout"
            and "stdout" not in result and not result.get("stdout_truncated") and not result.get("stderr")
            and "work_measurement" in result and "work_measurement_execution" not in result,
            "invalid worker receipt, output or verdict")
    # The receipt's CPU time is the cost of an instrumented run. Check
    # the accounting, then exclude it from prediction and from scoring.
    _, cpu, _ = observations.cpu_sample(result)
    wall_ms = uint(result.get("wall_time_ms"), "wall time")
    require(0 < wall_ms <= 60_000 and cpu <= long_worker.LIMIT * 1_000_000, "outside worker envelope")
    estimate = model.predict(result, frozen)["estimated_cpu_ns"]
    report = result["work_measurement"]
    model.worker_language(spec, report)
    require(client in (model.NEW_CLIENT, model.R1_CLIENT)
            and report["installation"]["client_sha256"] == client, "wrong worker build")
    work = measured_work(spec, report, cpu, wall_ms)
    features = model.features(work)
    require(features == model.report_features(report, frozen["engine"])
            and model.estimate_ns(features, frozen) == estimate, "different public and replay predictions")
    return work


def checked_receipts(specs, rows, frozen, streams, *, client=model.NEW_CLIENT):
    # Outputs and work can repeat. An identical response stream including
    # execution timings cannot establish a separate measurement.
    results = []
    for spec, row in zip(specs, rows, strict=True):
        results.append(checked_work(spec, row, frozen, client=client))
        stream = row["sse_sha256"]
        require(stream not in streams, "reused worker receipt")
        streams.add(stream)
    return results


def checked_runs(specs, captures, frozen, **header):
    for batch in captures:
        check_header(batch, **header)
        require(model.exact_object(batch["meta"], captures[0]["meta"]), "different worker host across repeats")
    streams = set()
    return [checked_receipts(specs, batch["rows"], frozen, streams) for batch in captures]


def reference_estimates(data, repeats, reference, requests):
    """Check every archived native label, then price one observation per run."""
    specs = reference.checked(data["reference"])
    captures = []
    for batch in (data, *repeats):
        require(set(batch) == {"reference", "meta", "rows"}, "wrong reference archive")
        reference.checked(batch["reference"])
        captures.append(dict(meta=batch["meta"], rows=batch["rows"]))
    frozen = model.read_model()
    runs = checked_runs(specs, captures, frozen, count=len(specs), requests=requests)
    estimates = [[model.estimate_ns(model.features(row), frozen) for row in run] for run in runs]
    return specs, frozen, estimates


def reference_cli(description, archive, reference, requests, score):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group()
    for name in ("prepare", "check", "pack"):
        mode.add_argument("--" + name, type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--libdir", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--archive", type=Path, default=archive)
    args = parser.parse_args()
    if args.prepare:
        if not args.sources:
            parser.error("supply the Aonohako checkout with --sources")
        packets = list(reference.registration(args.sources, args.libdir))
        specs = reference.checked([p[0] for p in packets])
        require(worker_inputs.write_requests(args.prepare, worker_inputs._checked(specs, packets)) == requests,
                "different reference requests")
        with Path(str(args.prepare) + ".reference").open("x") as out:
            json.dump(specs, out)
    if args.prepare or args.check:
        path = args.prepare or args.check
        rows = reference.checked(model.decode_report(Path(str(path) + ".reference").read_bytes()))
        print(worker_inputs.check_requests(path, count=len(rows), expected=requests))
        return
    if args.pack:
        if not args.reference:
            parser.error("supply the native timings with --reference")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows, reference=model.decode_report(args.reference.read_bytes()))
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


def score(data, *repeats):
    direct, seeds = fixed()
    frozen = model.read_model()
    # The first worker run supplies the single-run comparison. Never
    # average work, select a median or combine native votes across replays.
    batches = checked_runs(direct + seeds, (data, *repeats), frozen)
    rows = batches[0]
    runs = [direct, *(group[:len(direct)] for group in batches)]
    cells = [limit_stability.decisions(run[:66], frozen)
             + limit_stability.decisions(run[66:], frozen, additional=True) for run in runs]
    deadlines = limit_stability.compare(runs[:2], cells[:2])
    deadlines["worker_verdicts"] = contest.totals(cells[1])
    deadlines["worker_limits"] = contest.distinct_limits(runs[1], cells[1], frozen=frozen, coverage=True)
    deadlines["worker_repeats"] = limit_stability.compare(runs[1:], cells[1:], keep_limits=True)
    deadlines["changed_requests"] = [dict(cell=earlier["cell"], limit_ms=earlier["limit_ms"],
                                          direct_ns=earlier["predicted_ns"], worker_ns=now["predicted_ns"],
                                          native=now["native"])
                                     for earlier, now in zip(cells[0], cells[1], strict=True)
                                     if earlier["predicted"] != now["predicted"]]

    seeded = rows[len(direct):]
    before, after = (list(map(model.features, group)) for group in (seeds, seeded))
    original, estimates = ([model.estimate_ns(w, frozen) for w in group] for group in (before, after))
    changes = [abs(n - d) for n, d in zip(original, estimates, strict=True)]
    times = dict(same_work=sum(a == b for a, b in zip(before, after, strict=True)),
                 same_estimate=changes.count(0), max_ns=max(changes),
                 max_pct=round(max(100 * d / n for d, n in zip(changes, original, strict=True)), 5),
                 direct=peer.compare(seeds, original), worker=peer.compare(seeded, estimates),
                 worker_comparisons=corpus_transfer.comparisons(seeded, estimates))
    times["repeats"] = []
    for group in batches[1:]:
        repeat_ns = [model.estimate_ns(model.features(r), frozen) for r in group[len(direct):]]
        times["repeats"].append(dict(scores=peer.compare(seeds, repeat_ns),
                                     hypothetical_10pct_limits=model.integer_limits(seeds, repeat_ns),
                                     same_estimate=sum(x == y for x, y in zip(estimates, repeat_ns, strict=True))))
    return dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen), host=data["meta"],
                requests_sha256=worker_inputs.REQUESTS, by_language=dict(Counter(r["language"] for r in rows)),
                by_status=dict(Counter(r["result"]["status"] for r in data["rows"])),
                deadlines=deadlines, seeded=times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--repeat", action="append", type=Path, default=[],
                        help="also check a later worker capture, keeping the primary estimate separate")
    args = parser.parse_args()
    if args.pack:
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        capture = dict(meta=meta, rows=rows)
    else:
        capture = revision.read(args.archive)
    scores = score(capture, *map(revision.read, args.repeat))
    if args.pack:
        revision.write(args.archive, capture)
    print(json.dumps(scores, indent=2))
