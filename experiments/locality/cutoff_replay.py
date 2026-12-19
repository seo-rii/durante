"""Replay original Milan edit-distance and coin limits separately from completion times.

One execution per solver and input supplies work for all four CPU limits.
Keep the first ordinary worker estimate even if a later layout changes it.
All three votes per boot, including censored executions, remain verdicts.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import contest, cutoff_holdout as panel, deadline_holdout as deadline, default_model as model
from . import limit_coverage, limit_stability, recombined_limits, revision, transfer, worker_inputs, worker_replay
from collect import require


RECOMBINED_REQUESTS = "2d1d130ab9d3e83f9899384db93a372ad134541b50b61d170b4ac0ee8f3d4e1b"
REQUESTS = "91efe8f86de95c8c8b17d5cca28a419904aa8083200e3602c6999ac3694644ad"


def schedule(source):
    if source is recombined_limits:
        return 10, RECOMBINED_REQUESTS
    require(source is panel, "unknown cutoff study")
    return 14, REQUESTS


def archives(source):
    name = "recombined" if source is recombined_limits else "cutoff"
    return tuple(model.HERE / f"{name}-{suffix}.json.gz" for suffix in ("direct", "replay", "repeat", "third"))


def registration(source, rows):
    transfer.check_registration(source, rows)
    count, _ = schedule(source)
    limit_stability.check_registrations(rows, count, 4 * count)


def decisions(rows, frozen):
    estimates = [model.estimate_ns(model.features(r), frozen) for r in rows]
    return deadline.decisions(rows, estimates)


def summary(rows, cells, frozen):
    trials = [c["trials"] for r in rows for c in r["limits"]]
    by_boot = {}
    for boot in deadline.BOOTS:
        selected = [dict(c, native=Counter(t["status"] for t in votes if t["boot"] == boot))
                    for c, votes in zip(cells, trials, strict=True)]
        by_boot[boot] = contest.totals(selected)
    return dict(verdicts=contest.totals(cells), by_boot=by_boot,
                limits=contest.distinct_limits(rows, cells, frozen=frozen, coverage=True))


def score(direct, data, *repeats, source=panel):
    count, requests = schedule(source)
    fixed = transfer.validated_rows(source, direct, check=registration)
    frozen = model.read_model()
    captures = (data, *repeats)
    workers = worker_replay.checked_runs(fixed, captures, frozen, count=count, requests=requests)
    runs = [fixed, *workers]
    cells = [decisions(run, frozen) for run in runs]
    return dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen), host=data["meta"],
                requests_sha256=requests, reference_sha256=source.REFERENCE,
                direct=summary(fixed, cells[0], frozen), worker=summary(workers[0], cells[1], frozen),
                direct_to_worker=limit_stability.compare(runs[:2], cells[:2]),
                worker_repeats=limit_stability.compare(workers, cells[1:], keep_limits=True))


def registered_scores():
    """Check that neither set of verdicts reuses requests from an earlier grid."""
    references = limit_stability.references() + limit_stability.references(additional=True)
    results = {}
    for name, source in (("cutoff_worker", panel), ("recombined_worker", recombined_limits)):
        direct, *runs = map(revision.read, archives(source))
        results[name] = score(direct, *runs, source=source)
        references.extend(direct["reference"])
    limit_stability.check_registrations(references, 231 + 14 + 10, 566 + 56 + 40)
    return results


def _unanimous(grids):
    for grid in grids:
        repeats = grid["worker_repeats"]
        predictions = repeats["unanimous_predictions"]
        require(len(predictions) == repeats["distinct_cpu_limits"]["n"]
                and all(len(p["estimates_ns"]) == repeats["runs"] > 0 for p in predictions),
                "missing worker predictions")
        yield from predictions


def decision_constraints(original, registered):
    """Keep each worker pass on its original side of every unanimous limit."""
    grids = (original, registered["cutoff_worker"], registered["recombined_worker"])
    return [(ns, p["limit_ms"], ns > p["limit_ms"] * 1_000_000)
            for p in _unanimous(grids) for ns in p["estimates_ns"]]


def deadline_sensitivity(predictions):
    """Stress each distinct CPU decision once, using the worst of its worker passes.

    At integer ns resolution a finish includes equality and a timeout excludes
    it. Compute the closed interval for a common shift. Separately, count limits
    at risk if each estimate can move either way by the stated amount. Those
    counts include existing errors and need not be attainable simultaneously.
    """
    relative = {str(p): dict(finish=0, timeout=0) for p in (0, 1, 2, 5, 10)}
    absolute = {str(us): dict(finish=0, timeout=0) for us in (100, 500, 1000)}
    low = high = None
    for row in predictions:
        deadline = row["limit_ms"] * 1_000_000
        if row["native_timeout"]:
            kind = "timeout"
            ns = min(row["estimates_ns"])
            slack = ns - deadline - 1
            if low is None or -slack > low["shift_ns"]:
                low = dict(case=row["case"], limit_ms=row["limit_ms"], estimate_ns=ns, shift_ns=-slack)
        else:
            kind = "finish"
            ns = max(row["estimates_ns"])
            slack = deadline - ns
            if high is None or slack < high["shift_ns"]:
                high = dict(case=row["case"], limit_ms=row["limit_ms"], estimate_ns=ns, shift_ns=slack)
        for pct, counts in relative.items():
            counts[kind] += ns * int(pct) // 100 > slack
        for us, counts in absolute.items():
            counts[kind] += int(us) * 1000 > slack
    return dict(min_shift_ns=low and low["shift_ns"], max_shift_ns=high and high["shift_ns"],
                feasible=low is None or high is None or low["shift_ns"] <= high["shift_ns"],
                limiting_timeout=low, limiting_finish=high, at_risk_pct=relative, at_risk_us=absolute)


def combined_worker(original, registered):
    """Pool disjoint grids after registered_scores checked all six native votes.

    One cell can differ from another only in its output oracle. Keep all
    requests for the verdict matrix, but only one CPU decision per program,
    input and integer limit. The same repeat index is used across grids.
    """
    grids = [original, registered["cutoff_worker"], registered["recombined_worker"]]
    verdicts = [original["worker_verdicts"], *(g["worker"]["verdicts"] for g in grids[1:])]
    limits = [g["worker_repeats"]["distinct_cpu_limits"] for g in grids]
    per_run = [{key: sum(row[key] for row in run) for key in ("n", "native_timeouts", "false_pass", "false_timeout")}
               for run in zip(*(g["per_run"] for g in limits), strict=True)]
    statuses = (contest.AC, contest.WA, contest.TLE)
    counts = [v["unanimous"]["actual_to_predicted"] for v in verdicts]
    matrix = {a: {p: sum(c[a][p] for c in counts) for p in statuses} for a in statuses}
    coverage = [original["worker_limits"]["coverage"], *(g["worker"]["limits"]["coverage"] for g in grids[1:])]
    first = ((p["estimates_ns"][0], p["limit_ms"], p["native_timeout"]) for p in _unanimous(grids))
    return dict(pairs=sum(g["worker_repeats"]["n"] for g in grids),
                by_development_band=contest.band_counts(first, model.read_model()),
                coverage=limit_coverage.combine(coverage),
                deadline_sensitivity=deadline_sensitivity(_unanimous(grids)),
                requests=sum(v["cells"] for v in verdicts), split_requests=sum(v["split_cells"] for v in verdicts),
                actual_to_predicted=matrix, split_limits=sum(g["split"] for g in limits),
                flips=sum(g["flips"] for g in limits), per_run=per_run)


def read_registration(path, source=panel):
    rows = model.decode_report(path.read_bytes())
    registration(source, rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--check", type=Path)
    mode.add_argument("--capture", action="store_true", help="collect one fixed-layout direct replay")
    mode.add_argument("--pack", type=Path, help="validate and store a worker replay")
    parser.add_argument("--recombined", action="store_true", help="replay new pairs of known executables and inputs")
    parser.add_argument("--direct", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--repeat", action="append", type=Path, default=[])
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--timeout", type=int, default=900)
    for name in ("sources", "libdir", "drrun", "client", "v14", "reference"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    source = recombined_limits if args.recombined else panel
    direct_path, archive, *_ = archives(source)
    args.direct = args.direct or direct_path
    args.archive = args.archive or archive
    count, expected = schedule(source)
    if args.prepare or args.capture:
        if not args.sources:
            parser.error("supply the pinned Aonohako checkout with --sources")
        rows = source.references(args.sources)
        registration(source, rows)
    if args.prepare or args.check:
        path = args.prepare or args.check
        reference = Path(str(path) + ".reference")
        if args.prepare:
            requests = worker_inputs.write_requests(path, source.inputs(rows, args, with_oracle=True))
            require(requests == expected, "different reconstructed cutoff requests")
            with reference.open("x") as out:
                json.dump(rows, out)
        read_registration(reference, source)
        print(worker_inputs.check_requests(path, count=count, expected=expected))
        return
    if args.capture:
        if None in (args.drrun, args.client, args.v14, args.cpu) or args.direct.exists():
            parser.error("capture requires --cpu, --client, --v14, --drrun and a new --direct path")
        direct = transfer.capture(args, source, rows, check=registration)
        fixed = transfer.validated_rows(source, direct, check=registration)
        frozen = model.read_model()
        result = summary(fixed, decisions(fixed, frozen), frozen)
        revision.write(args.direct, direct)
    else:
        direct = revision.read(args.direct)
        if args.pack:
            if not args.reference:
                parser.error("supply the corresponding native reference")
            read_registration(args.reference, source)
            meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
            data = dict(meta=meta, rows=rows)
        else:
            data = revision.read(args.archive)
        result = score(direct, data, *map(revision.read, args.repeat), source=source)
        if args.pack:
            revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
