#!/usr/bin/env python3
"""Pair live v14 and v15 on the fixed historical panels after model freeze.

Run with setarch -R. Only use trusted archives and a trusted local installation.
--verify-only checks registrations and emits their digest without running a solver.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import tempfile

from . import archive_panel as archive, legacy_panel as legacy, benchmark, default_model, score_native as native
from collect import measurement_contract, require, uint


ROOTS = ("aonohako", "transfer", "scale", "rust", "counter", "observer", "paired")
PANELS = {**archive.EXPECTED, **{k: n for k, (_, n) in legacy.PANELS.items()}}
IDENTITY = (*native.IDENTITY, "registration_sha256", "expected_sha256", "reference")
MEASURED = ("arm", "cpu_ns", "wall_ns", *native.BASE, "activity", "locality", "first", "v14")
# Original registration order, request and file identities and all native
# reference readings. No local costs or counter values enter this digest.
REFERENCE = "21bc76818f09d7a87de0d37239dc723d58f4658c054c86ec2b9cb9f8082f002e"


def registered(args):
    prior = []
    for meta, binary, stdin in archive.iter_cases(args.aonohako, args.transfer, args.scale, args.rust,
                                                   args.existing):
        prior.append(meta)
        yield meta, binary, stdin
    yield from legacy.iter_cases(args.counter, args.observer, args.paired, args.existing, prior)


def reference(rows, existing):
    require(Counter(r["panel"] for r in rows) == PANELS
            and len({r["case"] for r in rows}) == len(rows), "wrong independent cohort")
    first = [r for r in rows if r["panel"] in archive.EXPECTED]
    previous = archive.exclusions(Path(existing))
    extended = legacy.prior_exclusions(existing, first)
    for row in rows:
        used = previous if row["panel"] in archive.EXPECTED else extended
        require(all(row[k] not in values for k, values in used.items()), "overlapping panel")
        standalone = row["panel"] in archive.RUST
        samples = row["gce_samples_ns"]
        require(row["reference"] == ("standalone_wait4" if standalone else "aonohako_wait_rusage")
                and (row["request_sha256"] is None) == standalone
                and isinstance(samples, list) and len(samples) == (6 if standalone else 7)
                and all(uint(t, "native sample") > 0 for t in samples), "invalid native reference")
    return default_model.fingerprint([{k: r[k] for k in IDENTITY} for r in rows])


def contract(*, current=False):
    # Old capture manifests bind the exact pre-revision model file.
    # Replaying them with new prices must not rewrite that provenance.
    raw = (default_model.HERE / ("model.json" if current else "basis.json")).read_bytes()
    frozen = json.loads(raw, object_pairs_hook=default_model.unique)
    digest = default_model.fingerprint(frozen)
    require(digest == (default_model.FROZEN_SHA256 if current else default_model.BASIS_SHA256),
            "changed capture model")
    return dict(schema=1, authority="diagnostic_only", integrity_verified=False,
                measurement_contract=measurement_contract(), engine_profile=default_model.PROFILE,
                source_commit=frozen["source_commit"], model_sha256=digest,
                model_file_sha256=benchmark.sha(raw),
                reference_sha256=REFERENCE, panels=list(PANELS), clock=True, aslr_disabled=True,
                engine_options=benchmark.ENGINE, client_options=["-rep_bytes"], **frozen["engine"])


def order(index):
    return ("v14", "v15") if index % 2 else ("v15", "v14")


def validate_activity(row, source):
    """Check the schema of a row against its authenticated capture source."""
    from . import transfer

    # Two clients already reported REP locality while still using activity v1.
    # The short v2 prototype is upgraded only by the sealed transfer replay.
    version = 1 if source in (default_model.SOURCE, transfer.PREVIOUS, transfer.BEFORE_LOOPS) else 2
    require(isinstance(row.get("activity"), dict) and row["activity"].get("version") == version,
            "activity version disagrees with capture source")
    return default_model.features(row)


def validate_pairs(meta, rows, expected, fields):
    require(set(meta) == {*expected, "cpu", "kernel", "model", "timeout"}
            and default_model.fingerprint({k: meta[k] for k in expected}) == default_model.fingerprint(expected)
            and uint(meta["cpu"], "cpu") >= 0 and uint(meta["timeout"], "timeout") > 0
            and all(isinstance(meta[k], str) and meta[k] for k in ("model", "kernel")),
            "incompatible installation or capture")
    for i, row in enumerate(rows):
        require(set(row) == {*fields, *MEASURED} and row["first"] == order(i)[0],
                "incomplete or reordered pair")
        validate_activity(row, expected["source_commit"])
    native.paired_cost(rows)


def validate(meta, rows, *, existing=default_model.HERE):
    validate_pairs(meta, rows, contract(), IDENTITY)
    require(reference(rows, existing) == REFERENCE, "changed independent registrations or readings")
    return meta, rows


def read_pairs(path):
    with Path(path).open() as stream:
        records = (json.loads(line, object_pairs_hook=default_model.unique) for line in stream)
        meta = next(records, None)
        require(isinstance(meta, dict), "missing capture header")
        return meta, list(records)


def load(path, *, existing=default_model.HERE):
    return validate(*read_pairs(path), existing=existing)


def verify_installation(args, clients, engine):
    paths = dict(drrun=args.drrun, core=args.drrun.parent.parent / "lib64/release/libdynamorio.so",
                 client=clients["v15"], v14=clients["v14"])
    require({k: benchmark.sha(p.read_bytes()) for k, p in paths.items()} == engine,
            "installation differs from model")
    require(bool(int(Path("/proc/self/personality").read_text(), 16) & 0x40000), "use setarch -R")
    require(os.sched_getaffinity(0) == {args.cpu}, "CPU affinity changed")


def pair(args, clients, index, meta, case):
    arms = order(index)
    runs = {arm: benchmark.measure(meta["case"], case, arm, args.drrun, clients, True,
                                   timeout=args.timeout) for arm in arms}
    require(all(r["case"] == meta["case"] and r["arm"] == arm for arm, r in runs.items()),
            "wrong measurement identity")
    baseline = {k: v for k, v in runs["v14"].items() if k not in ("case", "arm")}
    return {**meta, **runs["v15"], "first": arms[0], "v14": baseline}


def measure_pairs(args, work, inputs, header):
    engine = default_model.read_model()["engine"]
    if header["source_commit"] == default_model.NEW_SOURCE:
        engine = dict(engine, client=default_model.NEW_CLIENT)
    else:
        require(header["source_commit"] == default_model.SOURCE, "unknown capture source")
    require(all(header[k] == v for k, v in engine.items()), "different capture engine")
    host = benchmark.overhead.host_identity(args.cpu)
    meta = dict(header, cpu=args.cpu, model=host["cpu"]["model name"],
                kernel=host["kernel"], timeout=args.timeout)
    clients = {"v15": work / "libdurante.so", "v14": work / "libdurant4.so"}
    shutil.copyfile(args.client, clients["v15"])
    shutil.copyfile(args.v14, clients["v14"])
    os.sched_setaffinity(0, {args.cpu})
    verify_installation(args, clients, engine)
    require(benchmark.CLIENT == meta["client_options"], "unexpected client options")
    benchmark.overhead.MAX_CAPTURE = 8 << 20
    rows = []
    target = work / "Main"
    for i, (spec, binary, stdin) in enumerate(inputs):
        require(benchmark.sha(binary) == spec["binary_sha256"] and benchmark.sha(stdin) == spec["input_sha256"],
                "different binary or input")
        with target.open("xb") as stream:
            stream.write(binary)
        try:
            target.chmod(0o700)
            case = benchmark.Case(target, stdin, spec["expected_sha256"])
            rows.append(pair(args, clients, i, spec, case))
        finally:
            target.unlink()
    verify_installation(args, clients, engine)
    return meta, rows


def save(path, meta, rows):
    with path.open("x") as stream:
        for row in (meta, *rows):
            print(json.dumps(row, separators=(",", ":"), allow_nan=False), file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ROOTS:
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--existing", type=Path, default=default_model.HERE)
    parser.add_argument("--verify-only", action="store_true")
    for key in ("output", "client", "v14", "drrun"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.verify_only:
            rows = [row for row, _, _ in registered(args)]
            require(reference(rows, args.existing) == REFERENCE, "different registered panel")
            print(REFERENCE)
            return
        if not all((args.output, args.client, args.v14, args.drrun)):
            parser.error("supply --output --client --v14 --drrun")
        if args.output.exists() or args.cpu not in os.sched_getaffinity(0) or args.timeout <= 0:
            parser.error("use a new output path, available CPU and positive timeout")
        meta, rows = measure_pairs(args, work, registered(args), contract())
        validate(meta, rows, existing=args.existing)
        save(args.output, meta, rows)


if __name__ == "__main__":
    main()
