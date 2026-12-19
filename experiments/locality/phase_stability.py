"""Vary only the number of inert environment entries at fixed Linux layout.

Use setarch -R for capture. Each executable and stdin runs once per client
and environment count. The client order alternates within each case. Compare
estimated CPU spans, not elapsed launch times, at the same frozen prices.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
from statistics import median, quantiles
import tempfile

from . import benchmark, corpus_transfer, default_model as model, limit_stability, revision, transfer, validation, worker_inputs
from collect import require, uint


ARCHIVE = model.HERE / "phase-stability.json.gz"
BEFORE, BEFORE_CLIENT = transfer.BEFORE_SPACING, transfer.BEFORE_SPACING_CLIENT
COUNTS = (0, 1, 2, 4, 8, 16, 32, 64)
CLIENTS = ("before", "current")
PRIOR, DEADLINES = 66, 231
BASE_ENV = {"PATH": os.defpath, "LANG": "C", "LC_ALL": "C"}


def references():
    # Pin only the original requests and labels. No previous direct-run
    # work, clock setting or startup timing belongs in this experiment.
    deadlines = limit_stability.references() + limit_stability.references(additional=True)
    limit_stability.check_registrations(deadlines, DEADLINES, 566)
    seeded = revision.read(corpus_transfer.ARCHIVE)["reference"]
    require(model.fingerprint(seeded) == corpus_transfer.REFERENCE, "different seeded registration")
    rows = deadlines + seeded
    require(len(rows) == len({r["case"] for r in rows}) ==
            len({(r["binary_sha256"], r["input_sha256"]) for r in rows}) == 391, "wrong phase cohort")
    return rows


def environment(count):
    return {**BASE_ENV, **{f"DURANTE_CONTROL_{k:03}": "0" for k in range(count)}}


def identity(rows):
    engine = revision.engine()
    require(BEFORE_CLIENT != engine["client"] and BEFORE != model.NEW_SOURCE, "need two distinct phase clients")
    return dict(before_source=BEFORE, before=BEFORE_CLIENT, current_source=model.NEW_SOURCE, current=engine["client"],
                drrun=engine["drrun"], core=engine["core"], model_sha256=model.FROZEN_SHA256,
                requests_sha256=worker_inputs.REQUESTS, reference_sha256=model.fingerprint(rows),
                counts=list(COUNTS), environment_sha256=model.fingerprint([list(environment(n).items()) for n in COUNTS]),
                clock=False, aslr_disabled=True, client_options=["-rep_bytes"], engine_options=benchmark.ENGINE.copy())


def order(index):
    for offset, count in enumerate(COUNTS):
        for client in (CLIENTS if (index + offset) % 2 == 0 else CLIENTS[::-1]):
            yield count, client


def measure(args, target, tools, meta, cases):
    saved_env, saved_limit = benchmark.overhead.CHILD_ENV, benchmark.overhead.MAX_CAPTURE
    require(list(saved_env.items()) == list(BASE_ENV.items()), "different child environment")
    observations = []
    try:
        benchmark.overhead.MAX_CAPTURE = 8 << 20
        for index, (spec, binary, stdin) in enumerate(cases):
            with target.open("xb") as stream:
                stream.write(binary)
            try:
                target.chmod(0o700)
                require(benchmark.overhead.hash_file(target)["sha256"] == spec["binary_sha256"], "different Main")
                case = benchmark.Case(target, stdin, spec["expected_sha256"])
                for count, client in order(index):
                    benchmark.overhead.CHILD_ENV = environment(count)
                    require(benchmark.overhead.hash_file(tools[client])["sha256"] == meta[client],
                            "changed phase client")
                    row = benchmark.measure(spec["case"], case, "v15", args.drrun, {"v15": tools[client]}, False,
                                            timeout=args.timeout, keep_entries=True)
                    measured = revision.compact(spec, row, source=meta[client + "_source"])
                    observations.append(dict(client=client, added=count, measured=measured))
            finally:
                target.unlink()
    finally:
        benchmark.overhead.CHILD_ENV, benchmark.overhead.MAX_CAPTURE = saved_env, saved_limit
    return observations


def capture(args, work):
    rows = references()
    meta = identity(rows)
    os.sched_setaffinity(0, {args.cpu})
    # Two private copies with the same basename and equal-length directories.
    tools = dict(before=work / "before/libdurante.so", current=work / "after0/libdurante.so",
                 drrun=args.drrun, core=args.drrun.parent.parent / "lib64/release/libdynamorio.so")
    for client, path in zip(CLIENTS, (args.before, args.client), strict=True):
        tools[client].parent.mkdir()
        shutil.copyfile(path, tools[client])

    def verify():
        require(int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "use setarch -R")
        require(os.sched_getaffinity(0) == {args.cpu} and benchmark.CLIENT == meta["client_options"]
                and benchmark.ENGINE == meta["engine_options"]
                and all(benchmark.overhead.hash_file(p)["sha256"] == meta[k] for k, p in tools.items()),
                "different phase installation or CPU")

    verify()
    host = benchmark.overhead.host_identity(args.cpu)
    records = measure(args, work / "Main", tools, meta, worker_inputs.packets(args.packets, rows))
    verify()
    return dict(meta=meta, cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"],
                timeout=args.timeout, records=records, records_sha256=model.fingerprint(records))


def validate(data):
    rows = references()
    meta = identity(rows)
    require(set(data) == {"meta", "cpu", "model", "kernel", "timeout", "records", "records_sha256"}
            and model.fingerprint(data["meta"]) == model.fingerprint(meta)
            and uint(data["cpu"], "CPU") >= 0 and uint(data["timeout"], "timeout") > 0
            and all(isinstance(data[k], str) and data[k] for k in ("model", "kernel"))
            and model.fingerprint(data["records"]) == data["records_sha256"], "different phase capture")
    groups = {(c, n): [] for c in CLIENTS for n in COUNTS}
    schedule = (pair for i in range(len(rows)) for pair in order(i))
    for (count, client), record in zip(schedule, data["records"], strict=True):
        require(set(record) == {"added", "client", "measured"} and uint(record["added"], "added") == count
                and record["client"] == client, "wrong phase schedule")
        groups[client, count].append(record["measured"])
    # Include both elapsed counters in the comparison so identical work
    # remains valid while an entire copied set of observations does not.
    require(len(set(map(model.fingerprint, groups.values()))) == len(groups), "reused phase capture")
    return {c: [revision.attach(rows, groups[c, n], source=meta[c + "_source"]) for n in COUNTS] for c in CLIENTS}


def spans(runs, frozen):
    """Measure max minus min. As in limit_stability.compare, use run zero as the percent denominator."""
    estimates = [validation.times(rows, {"ordinary": frozen})["ordinary"] for rows in runs]
    values = []
    for row, ns in zip(runs[0], zip(*estimates, strict=True), strict=True):
        span = max(ns) - min(ns)
        values.append(dict(case=row["case"], span_ns=span, span_pct=100 * span / ns[0], estimates_ns=list(ns)))

    def summary(key):
        numbers = [v[key] for v in values]
        worst = max(values, key=lambda v: v[key])
        return dict(median=round(median(numbers), 5), p95=round(quantiles(numbers, n=20, method="inclusive")[-1], 5),
                    maximum=round(worst[key], 5), worst_case=worst["case"], estimates_ns=worst["estimates_ns"])

    return dict(n=len(values), same_estimate=sum(not v["span_ns"] for v in values),
                ns=summary("span_ns"), pct_of_zero_added=summary("span_pct"))


def paired_work(runs):
    fields = (*model.native.BASE, *model.native.REP_FIELDS)
    activity = ("blocks", "changes", "addresses")
    different = Counter({k: 0 for k in (*fields, *activity)})
    pairs = exact = 0
    for left, right in zip(runs["before"], runs["current"], strict=True):
        for a, b in zip(left, right, strict=True):
            pairs += 1
            exact += all(a[k] == b[k] for k in fields)
            different.update(k for k in fields if a[k] != b[k])
            different.update(k for k in activity if a["activity"][k] != b["activity"][k])
    return dict(pairs=pairs, same_instructions_and_rep=exact, different=dict(different))


def score(data):
    runs = validate(data)
    frozen = model.read_model()
    result = dict(authority="diagnostic_only", counts=list(COUNTS), model_sha256=model.FROZEN_SHA256,
                  clients={c: data["meta"][c] for c in CLIENTS},
                  host={k: data[k] for k in ("cpu", "kernel", "model")},
                  pairs=paired_work(runs), launches=len(data["records"]))
    for client, group in runs.items():
        deadlines = [rows[:DEADLINES] for rows in group]
        decisions = [limit_stability.decisions(rows[:PRIOR], frozen)
                     + limit_stability.decisions(rows[PRIOR:], frozen, additional=True) for rows in deadlines]
        result[client] = dict(deadlines=limit_stability.compare(deadlines, decisions),
                              seeded=spans([rows[DEADLINES:] for rows in group], frozen), all=spans(group, frozen))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    for key in ("packets", "drrun", "before", "client"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.capture:
        if (not all((args.packets, args.drrun, args.before, args.client)) or args.archive.exists()
                or args.cpu not in os.sched_getaffinity(0) or args.timeout <= 0):
            parser.error("supply registered packets, launcher, both clients, available CPU and a new archive")
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args, Path(tmp))
        result = score(data)
        revision.write(args.archive, data)
    else:
        result = score(revision.read(args.archive))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
