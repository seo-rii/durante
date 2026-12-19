"""New inputs to 18 known C++/Rust executables on one Milan worker.

The native subset reuses transfer, parallel and peer solvers. This is an
input-transfer check after client selection, not a new-problem holdout.
--mixed points to the amended v2/ordinary-reference directory.
"""
import argparse
import base64
from collections import Counter
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
from statistics import median
import tempfile

from . import benchmark, contest, default_model as model, independent, long_worker
from . import parallel, peer, revision, size_transfer, transfer_limits, validation
from .archive_panel import verified
from collect import require


ARCHIVE = model.HERE / "mixed-transfer.json.gz"
PANELS = {"scalar-coins": 8, "scalar-grid": 8, "native-transfer": 8, "simd": 4, "threaded": 4}
IDENTITY = (*size_transfer.IDENTITY, "packet_sha256")
# These pin the worker, schedule, sealed packet directory and full 336-trial journal.
PINS = {
    "platform.json": "a9e238bcc5d80f23f0489905bb749e1093a00a6c3c64d9e77b890594c058ec22",
    "identity.json": "027b9d447039662e1950d37641077df5782d1f8686810b78ccaf5368e0617d70",
    "reference-labels.json": "9b302d86533af7166861be4784dcb4917bb0245649939f5ae0426a034347c87d",
}
REFERENCE = "804e7d6c9bd5e9a76270f472770348418a01005c587d43f53fd1721062dfbb78"
PRIOR = "da3eea66a81344a8b6a2a26aafb0aaadad34cf5391d24db612d6826e59f063db"


def receipt(trial, spec):
    """Each of the 224 native responses has exactly one stdout log before its result."""
    require(trial["valid"] is True and trial["mode"] == "ordinary" and trial["http_status"] == 200
            and trial["status"] == "Accepted" and trial["expected_stdout_sha256"] == spec["expected_sha256"]
            and all(trial[k] == spec[k] for k in ("case_id", "request_sha256", "input_sha256",
                                                  "artifact_digests")), "different native request")
    raw = trial["response_body"].encode()
    require(benchmark.sha(raw) == trial["sse_sha256"], "changed native response")
    frames = raw.rstrip(b"\n").split(b"\n\n")
    events = [frame.split(b"\ndata: ") for frame in frames]
    require([name for name, _ in events] == [b"event: progress", b"event: progress", b"event: log",
                                             b"event: result"], "unexpected native response")
    log, result = (json.loads(data, object_pairs_hook=model.unique) for _, data in events[-2:])
    verified(log["chunk"].encode(), spec["expected_sha256"])
    cpu = result["cpu_accounting"]
    require(log["stream"] == "stdout" and result.get("stdout", log["chunk"]) == log["chunk"]
            and not result.get("stderr") and not result.get("stderr_truncated")
            and not {"cpu_time_sampling", "raw_cpu_time_ns", "work_measurement_shadow",
                     "work_measurement_observation"}.intersection(result)
            and cpu == trial["accounting"] and cpu["selected_source"] == "wait_rusage"
            and type(trial["raw_cpu_ns"]) is int and cpu["wait_target_ns"] == trial["raw_cpu_ns"],
            "invalid ordinary receipt")
    # Verify accepted status, nanoseconds, ceil-ms, peak selection and user+system-baseline.
    case = dict(case=spec["case_id"], expected_stdout=log["chunk"])
    return long_worker.receipt(case, "ordinary", 20_000, dict(result, stdout=log["chunk"]))


def references(directory):
    def read(name, digest=None):
        raw = verified((directory / name).read_bytes(), digest or PINS[name])
        return json.loads(raw, object_pairs_hook=model.unique)

    platform = read("platform.json")
    identity = read("identity.json")
    labels = read("reference-labels.json")
    host, worker = identity["host"], identity["worker"]
    seal = read("bundle.seal.json", identity["bundle_sha256"])["files"]
    require(platform["cpu_platform"] == "AMD Milan" and platform["machine_type"] == "n2d-standard-4"
            and platform["threads_per_core"] == 1 and host["models"] == ["AMD EPYC 7B13"]
            and host["affinity"] == worker["affinity"] == [1] and identity["ordinary"] is True
            and host["inherited_thp_disable"] == 0 and identity["process_policy"]["THP_enabled"] == "1"
            and identity["server_sha256"] == seal["aonohako"]
            and identity["runtime_bundle_sha256"] == seal["runtime.tar.gz"]
            and all(identity[k + "_sha256"] == labels[k + "_sha256"] == seal[k + ".json"]
                    for k in ("manifest", "schedule")), "different Milan worker or registration")
    cases = read("manifest.json", seal["manifest.json"])["cases"]
    schedule = read("schedule.json", seal["schedule.json"])
    names = [s["case_id"] for s in cases]
    rounds = schedule["gce_rounds"]
    require(len(names) == len(set(names)) == 48 and names == schedule["case_order"]
            and set(names) == set(labels["reference"]) and schedule["manifest_sha256"] == seal["manifest.json"]
            and schedule["gce_affinity"] == [1] and schedule["gce_repeats"] == len(rounds) == 7
            and all(sorted(seq) == sorted(names) for seq in rounds), "different mixed schedule")
    native = {s["case_id"]: s for s in cases if s["language"] in size_transfer.LANGUAGES}
    samples = {name: [] for name in native}
    raw = verified((directory / "raw.jsonl.gz").read_bytes(), labels["raw_sha256"])
    order = ((rep, name) for rep, seq in enumerate(rounds, 1) for name in seq)
    with gzip.open(BytesIO(raw)) as stream:
        for i, ((rep, name), line) in enumerate(zip(order, stream, strict=True), 1):
            trial = json.loads(line, object_pairs_hook=model.unique)
            require((trial["ordinal"], trial["rep"], trial["case_id"]) == (i, rep, name)
                    and trial["worker_nonce"] == worker["worker_nonce"]
                    and trial["boot_id"] == host["boot_id"], "wrong trial or worker")
            if name in native:
                samples[name].append(receipt(trial, native[name]))
    rows = []
    for name, spec in native.items():
        times = samples[name]
        require(labels["reference"][name] == dict(samples_ns=times, median_ns=median(times),
                                                   request_sha256=spec["request_sha256"]), "wrong native labels")
        rows.append(dict(case=name, panel=spec["group"], variant=spec["variant"], problem=spec["problem"],
                         language=spec["language"], source_sha256=spec["source_sha256"],
                         binary_sha256=spec["artifact_digests"]["Main"], input_sha256=spec["input_sha256"],
                         expected_sha256=spec["expected_sha256"], request_sha256=spec["request_sha256"],
                         packet_sha256=seal[name + ".json.gz"], gce_samples_ns=times))
    return rows


def prior_rows():
    """Pin identities only. A new client capture may change the old counters."""
    rows = [*model.training()[1], *independent.read_pairs(validation.INPUTS)[1],
            *model.native.load(parallel.INPUTS, "parallel")[1], *revision.read(contest.ARCHIVE)["rows"],
            *revision.read(transfer_limits.ARCHIVE)["reference"], *revision.read(size_transfer.ARCHIVE)["rows"]]
    rows.extend(r for r in revision.read(peer.ARCHIVE)["reference"]["rows"] if r["panel"] != peer.REPEAT)
    keys = ("panel", "case", *size_transfer.SOLVER, "input_sha256")
    identities = [[*(r[k] for k in keys), r.get("request_sha256"),
                   [c["request_sha256"] for c in r.get("limits", [])]] for r in rows]
    require(model.fingerprint(sorted(identities)) == PRIOR, "changed prior registrations")
    return rows


def check_transfer(rows, prior):
    known = {tuple(r[k] for k in size_transfer.SOLVER) for r in prior}
    require(all(tuple(r[k] for k in size_transfer.SOLVER) in known for r in rows), "unknown solver")
    # Unique stdin digests also exclude a repeated (ELF, stdin) pair.
    for key in ("case", "input_sha256", "request_sha256"):
        seen = {r.get(key) for r in prior}
        if key == "request_sha256":
            seen.update(c[key] for r in prior for c in r.get("limits", []))
        values = {r[key] for r in rows}
        require(len(values) == len(rows) and values.isdisjoint(seen), "reused " + key)


def check_reference(rows):
    require(model.fingerprint([{k: row[k] for k in IDENTITY} for row in rows]) == REFERENCE
            and Counter(r["panel"] for r in rows) == PANELS, "changed mixed registration or timing")
    check_transfer(rows, prior_rows())


def inputs(directory, rows):
    for row in rows:
        packet = verified((directory / (row["case"] + ".json.gz")).read_bytes(), row["packet_sha256"])
        wire = verified(gzip.decompress(packet), row["request_sha256"])
        body = json.loads(wire, object_pairs_hook=model.unique)
        main, = body["binaries"]
        require(main["name"] == body["entry_point"] == "Main" and body["lang"] == row["language"]
                and body["problem_id"] == "component-followup-" + row["case"]
                and body["limits"]["time_ms"] == 20_000, "wrong mixed request")
        binary = verified(base64.b64decode(main["data_b64"], validate=True), row["binary_sha256"])
        stdin = verified(body["stdin"].encode(), row["input_sha256"])
        verified(body["expected_stdout"].encode(), row["expected_sha256"])
        yield row, binary, stdin


def contract():
    return dict(revision.contract(), panels=list(PANELS), reference_sha256=REFERENCE, prior_sha256=PRIOR,
                receipts=PINS)


def capture(args, work, rows):
    meta, paired = independent.measure_pairs(args, work, inputs(args.mixed, rows), contract())
    return dict(meta=meta, rows=paired, rows_sha256=model.fingerprint(paired))


def validate(data):
    require(set(data) == {"meta", "rows", "rows_sha256"}
            and model.fingerprint(data["rows"]) == data["rows_sha256"], "changed mixed capture")
    rows = data["rows"]
    check_reference(rows)
    independent.validate_pairs(data["meta"], rows, contract(), (*IDENTITY, *model.native.REP_FIELDS))
    return rows


def score(data):
    import numpy as np

    rows = validate(data)
    prices = model.read_model()
    estimates = [model.estimate_ns(model.features(r), prices) for r in rows]
    predictions = np.asarray(estimates) / 1e6
    costs = model.native.paired_cost(rows)

    def metrics(select):
        fields = model.native.metric(rows, predictions, select)
        return {k: fields[k] for k in ("n", "median_pct", "p95_pct", "p95_ms", "within_20pct",
                                       "within_30pct", "within_30pct_or_10ms", "zero_within_10ms")}

    return dict(known_solvers=len({r["binary_sha256"] for r in rows}), all=metrics(lambda r: True),
                below_100ms=metrics(lambda r: median(r["gce_samples_ns"]) < 100_000_000),
                at_least_100ms=metrics(lambda r: median(r["gce_samples_ns"]) >= 100_000_000),
                by_language={k: metrics(lambda r: r["language"] == k) for k in size_transfer.LANGUAGES},
                by_panel={k: metrics(lambda r: r["panel"] == k) for k in PANELS},
                scaling=size_transfer.scaling(rows, estimates), cpu_v15_over_v14=costs["costs"],
                work_changes=costs["work_changes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--capture", action="store_true")
    op.add_argument("--verify-only", action="store_true")
    for name in ("mixed", "drrun", "client", "v14"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.capture or args.verify_only:
        if args.mixed is None:
            parser.error("supply --mixed with the v2/ordinary-reference directory")
        rows = references(args.mixed)
        check_reference(rows)
        if args.verify_only:
            print(json.dumps(dict(reference=REFERENCE, verified=sum(1 for _ in inputs(args.mixed, rows)))))
            return
        if (None in (args.drrun, args.v14, args.client) or args.cpu not in os.sched_getaffinity(0)
                or args.timeout <= 0 or args.archive.exists()):
            parser.error("supply --drrun --client --v14 --cpu, positive timeout and a new --archive")
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args, Path(tmp), rows)
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
