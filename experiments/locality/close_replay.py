"""Repeat the closest registered Milan CPU decisions on two ordinary worker paths."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

from . import contest, cutoff_replay as cutoff, default_model as model, limit_stability, long_worker as worker
from . import observations, revision, worker_inputs, worker_replay
from collect import require, uint

ARCHIVE = model.HERE / "close-replay.json.gz"
# Freeze the 13 selected predictions from the original 624 unanimous decisions,
# the exact packets, and the schedule including the derived native requests.
SELECTION = "074a87a053b617b3308b68817eb7d3541659064c07313d047231651ea1216377"
PACKETS = "3bc3996adea0517ec69904ac9689fa1c77aa0521d969eca2b1ada03d501dad79"
SCHEDULE = "668761a7b023056db603e9f98fca69fd3e1671294f177b69783c9d804e88e609"


def slack(prediction, ns):
    deadline = prediction["limit_ms"] * 1_000_000
    # Ties finish. A negative slack indicates a different decision.
    return ns - deadline - 1 if prediction["native_timeout"] else deadline - ns


def close(prediction):
    return any(slack(prediction, ns) < max(1_000_000, ns // 20) for ns in prediction["estimates_ns"])


def registration(original=None, extra=None):
    if original is None:
        data = [revision.read(path) for path in (worker_replay.ARCHIVE, *worker_replay.REPEATS)]
        original = worker_replay.score(*data)["deadlines"]
    if extra is None:
        extra = cutoff.registered_scores()
    grids = original, extra["cutoff_worker"], extra["recombined_worker"]
    all_limits = list(cutoff._unanimous(grids))
    selected = [p for p in all_limits if close(p)]
    by_case = {p["case"]: p for p in selected}
    require(len(all_limits) == 624 and len(selected) == len(by_case) == 13, "different close decisions")
    specs = limit_stability.references() + limit_stability.references(additional=True)
    specs.extend(revision.read(cutoff.archives(cutoff.panel)[0])["reference"])
    rows = [(i, s, by_case[s["case"]]) for i, s in enumerate(specs) if s["case"] in by_case]
    require(model.fingerprint([p for _, _, p in rows]) == SELECTION, "changed close registration")
    return rows


def prepare(out, original, edit):
    worker_inputs.check_requests(original)
    worker_inputs.check_requests(edit, count=14, expected=cutoff.REQUESTS)
    by_index = {i: spec for i, spec, _ in registration()}
    with gzip.open(out, "xb", compresslevel=1) as dest:
        for offset, path in ((0, original), (231, edit)):
            with gzip.open(path, "rb") as src:
                for j, line in enumerate(src):
                    if offset == 0 and j >= 231:
                        break
                    if offset + j in by_index:
                        worker_inputs.checked_packet(by_index[offset + j], model.decode_report(line))
                        dest.write(line)


def check_requests(path):
    worker_inputs.check_requests(path, count=13, expected=PACKETS)
    with gzip.open(path, "rb") as source:
        pairs = [tuple(map(worker.digest, worker.close_requests(line[:-1]))) for line in source]
    hashes = [pairs[i][1 if automatic else 0] for i, automatic in worker.close_plan(len(pairs))]
    require(model.fingerprint(hashes) == SCHEDULE, "different paired schedule")


def observed(spec, row, frozen):
    result = row["result"]
    expected = spec["expected_sha256"]
    status = contest.AC if expected == spec.get("oracle_sha256", expected) else contest.WA
    require(set(row) == {"request_sha256", "sse_sha256", "stdout_sha256", "result"}
            and row["stdout_sha256"] == spec["expected_sha256"] and result.get("status") == status
            and result.get("verdict_source") == "stdout" and "stdout" not in result
            and not result.get("stderr") and not result.get("stdout_truncated"), "wrong native output")
    _, timed_out, cpu, prediction = observations.observation(result, frozen)
    require(not timed_out and cpu <= worker.LIMIT * 1_000_000
            and 0 < uint(result.get("wall_time_ms"), "wall time") <= 60_000, "outside native envelope")
    report = model.batch_observation(result)
    model.worker_language(spec, report)
    require(report["installation"]["client_sha256"] == model.NEW_CLIENT, "different client")
    return prediction["estimated_cpu_ns"]


def score(data, original=None, extra=None):
    selected = registration(original, extra)
    frozen = model.read_model()
    plan = list(worker.close_plan(len(selected)))
    worker_replay.check_header(data, count=len(plan), requests=SCHEDULE)
    # A repeated request must supply a fresh receipt, including relative
    # to the measurements that selected the boundary cases.
    previous = (worker_replay.ARCHIVE, *worker_replay.REPEATS, *cutoff.archives(cutoff.panel)[1:])
    seen = {row["sse_sha256"] for path in previous for row in revision.read(path)["rows"]}
    estimates = {key: [[] for _ in selected] for key in ("direct", "automatic")}
    for row, (index, automatic) in zip(data["rows"], plan, strict=True):
        wire = row["sse_sha256"]
        require(worker.valid_digest(wire) and wire not in seen, "invalid or repeated worker stream")
        seen.add(wire)
        _, spec, _ = selected[index]
        if automatic:
            ns = observed(spec, row, frozen)
        else:
            work = worker_replay.checked_work(spec, row, frozen)
            ns = model.estimate_ns(model.features(work), frozen)
        estimates["automatic" if automatic else "direct"][index].append(ns)

    result = dict(authority="diagnostic_only", host=data["meta"], model_sha256=model.fingerprint(frozen),
                  pairs=len(selected), requests=len(plan), limits=Counter(
                      "timeout" if p["native_timeout"] else "finish" for _, _, p in selected))
    for name, groups in estimates.items():
        gaps, per_case = [], []
        for (_, spec, prediction), values in zip(selected, groups, strict=True):
            margins = [slack(prediction, ns) for ns in values]
            gaps.extend(margins)
            per_case.append(dict(case=spec["case"], limit_ms=prediction["limit_ms"],
                                 native_timeout=prediction["native_timeout"], n=len(values),
                                 min_ns=min(values), max_ns=max(values), median_ns=median(values),
                                 errors=sum(x < 0 for x in margins), min_slack_ns=min(margins)))
        result[name] = dict(measurements=len(gaps), errors=sum(x < 0 for x in gaps),
                            changed_cases=sum(bool(x["errors"]) for x in per_case),
                            min_slack_ns=min(gaps), cases=per_case)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("prepare", "check", "pack"):
        mode.add_argument("--" + name, type=Path)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--cutoff", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.prepare:
        if not args.requests or not args.cutoff:
            parser.error("supply the worker --requests and --cutoff packets")
        prepare(args.prepare, args.requests, args.cutoff)
    if args.prepare or args.check:
        check_requests(args.prepare or args.check)
        print(SCHEDULE)
        return
    if args.pack:
        if not args.requests or args.archive.exists():
            parser.error("supply --requests and an unused archive path")
        check_requests(args.requests)
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
