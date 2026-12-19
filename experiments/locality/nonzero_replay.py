"""Replay the exit-code-1 controls through the ordinary default worker.

The 20 s envelope allows the process to exit. Only the original 96 ms
executions can tell us whether the native judge saw a timeout first.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import default_model as model, long_worker, nonzero_reference as reference
from . import observations, revision, worker_inputs, worker_replay
from collect import Invalid, require, uint


ARCHIVE = model.HERE / "nonzero-replay.json.gz"


def checked_receipt(spec, row, frozen):
    result = row["result"]
    require(set(row) == {"request_sha256", "sse_sha256", "stdout_sha256", "result"}
            and long_worker.valid_digest(row["sse_sha256"]) and row["stdout_sha256"] == spec["expected_sha256"]
            and "stdout" not in result and not result.get("stdout_truncated") and not result.get("stderr")
            and not result.get("stderr_truncated") and result.get("status") == reference.RE
            and result.get("verdict_source") == "exit_code" and uint(result.get("exit_code"), "exit") == 1
            and "work_measurement" in result and "work_measurement_execution" not in result,
            "invalid nonzero receipt, output or verdict")
    _, cpu, _ = observations.cpu_sample(result)
    wall = uint(result.get("wall_time_ms"), "wall time")
    require(0 < wall <= 60_000 and cpu <= long_worker.LIMIT * 1_000_000, "outside worker envelope")
    report = result["work_measurement"]
    model.worker_language(spec, report)
    model.report_features(report, frozen["engine"])
    require(report["installation"]["client_sha256"] == model.NEW_CLIENT, "wrong worker build")
    # A completed counter stream does not make the submission successful.
    # Test the public envelope, never pass the stripped report as a substitute.
    try:
        model.predict(result, frozen, limit_ms=spec["limit_ms"])
    except Invalid as exc:
        if str(exc) != "unsuccessful Aonohako run":
            raise
    else:
        raise Invalid("accepted a failed execution for prediction")


def score(data):
    specs = reference.references()
    worker_replay.check_header(data, count=len(specs), requests=reference.REQUESTS)
    frozen = model.read_model()
    for spec, row in zip(specs, data["rows"], strict=True):
        checked_receipt(spec, row, frozen)
    require(len({row["sse_sha256"] for row in data["rows"]}) == len(specs), "reused worker receipt")
    outcomes = Counter(t["status"] for spec in specs for t in spec["trials"])
    votes = Counter(spec["unanimous"] or "split" for spec in specs)
    return dict(authority="diagnostic_only", host=data["meta"], reference_sha256=reference.REFERENCE,
                requests_sha256=reference.REQUESTS, native_limit_ms=reference.LIMIT, native_trials=outcomes,
                native_by_input=votes, worker_limit_ms=long_worker.LIMIT, correct_output_exit_1=len(specs),
                refused_predictions=len(specs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("prepare", "check", "pack"):
        mode.add_argument("--" + name, type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--libdir", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.prepare:
        if not args.sources:
            parser.error("supply the Aonohako checkout with --sources")
        packets = reference.registration(args.sources, args.libdir)
        require(worker_inputs.write_requests(args.prepare, packets) == reference.REQUESTS,
                "different nonzero requests")
    if args.prepare or args.check:
        print(worker_inputs.check_requests(args.prepare or args.check, count=len(reference.references()),
                                           expected=reference.REQUESTS))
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
