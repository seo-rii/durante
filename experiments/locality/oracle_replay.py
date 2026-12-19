"""Replay the exact alternate answers used by two Milan deadline studies.

Eight unchanged solvers and inputs have requests with a different judge
answer. Preserve the worker's real Wrong Answer result for each of them.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import contest, default_model as model, revision, transfer_limits, worker_inputs, worker_replay
from .archive_panel import digest
from collect import require


ARCHIVE = model.HERE / "oracle-replay.json.gz"
REPEATS = (model.HERE / "oracle-repeat.json.gz", model.HERE / "oracle-third.json.gz")
REQUESTS = "ce603e8ba7b13f90b061e8f0cae04ff242f54d10e70bc2fb01cba4c892d1ee27"
ANSWER = b"-1\n"  # Both native plans use the same deliberately wrong answer.


def alternate(rows):
    require(model.fingerprint(rows) == transfer_limits.REFERENCE, "changed native deadlines")
    for index, row in enumerate(rows):
        limits = [c for c in row["limits"] if c["mode"] == "wrong"]
        if limits:
            require(all(c["oracle_sha256"] == digest(ANSWER) != row["expected_sha256"] for c in limits),
                    "different alternate answer")
            yield index, dict(row, oracle_sha256=digest(ANSWER), limits=limits)


def registration(sources, shared, dc):
    packets = transfer_limits.registered(sources, shared, dc)
    for index, spec in alternate([r for r, _, _ in packets]):
        _, binary, stdin = packets[index]
        yield spec, binary, stdin, ANSWER


def references():
    return [row for _, row in alternate(revision.read(transfer_limits.ARCHIVE)["reference"])]


def score(data, *repeats):
    specs = references()
    frozen = model.read_model()
    captures = (data, *repeats)
    worker_replay.checked_runs(specs, captures, frozen, count=len(specs), requests=REQUESTS)
    outcomes = []
    for batch in captures:
        cells = []
        for spec, row in zip(specs, batch["rows"], strict=True):
            for cell in spec["limits"]:
                result = model._simulate(row["result"], frozen, cell["limit_ms"])
                cells.append(dict(predicted=result["simulated_verdict"],
                                  native=Counter(t["status"] for t in cell["trials"])))
        outcomes.append(contest.totals(cells))
    return dict(authority="diagnostic_only", host=data["meta"], requests_sha256=REQUESTS,
                model_sha256=model.fingerprint(frozen), pairs=len(specs), runs=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("prepare", "check", "pack"):
        mode.add_argument("--" + name, type=Path)
    for name in ("sources", "shared", "dc"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.prepare:
        if not (args.sources and args.shared and args.dc):
            parser.error("supply --sources, --shared and --dc")
        packets = registration(args.sources, args.shared, args.dc)
        require(worker_inputs.write_requests(args.prepare, packets) == REQUESTS, "different alternate requests")
    if args.prepare or args.check:
        print(worker_inputs.check_requests(args.prepare or args.check, count=len(references()), expected=REQUESTS))
        return
    if args.pack:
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
