"""Test new inputs to known solvers against historical Milan worker CPU.

The two cohorts reuse development binaries. They test transfer across
inputs, including input shapes, not generalization to new problems.
--verify-only checks the original registrations and packets in memory.
"""
import argparse
import base64
from collections import defaultdict
import gzip
from itertools import pairwise
import json
import lzma
import os
from pathlib import Path
from statistics import median
import tempfile

from . import benchmark, default_model as model, independent, native_panel, revision
from .archive_panel import git, verified
from collect import require

ARCHIVE = model.HERE / "size-transfer.json.gz"
AONOHAKO = "ae1322612ad40fa664bdf4edc35f8c041a68d5e7"
PANELS = {"long-native": ("long", "xz", 12), "confirmation100-blind": ("blind", "gz", 40)}
LANGUAGES = ("CPP20", "RUST2024")
IDENTITY = (*model.native.IDENTITY, "expected_sha256", "variant")
SOLVER = ("problem", "language", "source_sha256", "binary_sha256")
# Registration order, solver, packet, oracle, and all seven CPU receipts.
REFERENCE = "e59f101e2cbc06c7f1a147ccb6fe038374e3480d820492e20925a3eba05e29e0"


def references(aonohako):
    rows = []
    for panel, (_, extension, size) in PANELS.items():
        def read(name):
            return git(aonohako, f"docs/durante/component-{panel}/" + name, AONOHAKO)

        plan = read("registration.json")
        host = json.loads(read("evidence/gce/platform.json"))
        identity = json.loads(read("evidence/gce/identity.json"))
        require(host["registration_sha256"] == identity["registration_sha256"] == benchmark.sha(plan)
                and host["cpu_platform"] == "AMD Milan" and host["threads_per_core"] == 1
                and identity["worker"]["affinity"] == [1], "different native host")
        plan = json.loads(plan)
        manifest = plan["request_manifest_sha256"]
        cases = json.loads(verified(read("request-manifest.json"), manifest))["cases"]
        require(plan["gce_repeats"] == 7 and plan["case_order"] == [s["case_id"] for s in cases]
                and all(plan[k] == identity[k] for k in ("request_manifest_sha256", "server_sha256",
                                                         "runtime_bundle_sha256")), "wrong registration")
        selected = {s["case_id"]: s for s in cases if s["language"] in LANGUAGES}
        raw = read("evidence/gce/trials.jsonl." + extension)
        trials = (lzma if extension == "xz" else gzip).decompress(raw).splitlines()
        require(len(selected) == size and len(trials) == 7 * len(cases), "incomplete cohort")
        for i, line in enumerate(trials, 1):
            trial = json.loads(line)
            require(trial["ordinal"] == i and trial["worker_nonce"] == identity["worker"]["worker_nonce"]
                    and all(trial[k] == identity[k] for k in ("boot_id", "registration_sha256",
                                                              "server_sha256", "runtime_bundle_sha256"))
                    and trial["cpu_ns"] == trial["accounting"]["wait_target_ns"], "wrong native receipt")
        samples = native_panel.registered_samples(selected, trials, manifest)
        for name, spec in selected.items():
            # Twenty short names also occur in native216 with other inputs.
            rows.append(dict(panel=panel, case=panel + "/" + name, variant=spec["variant"],
                             problem=spec["problem"], language=spec["language"], source_sha256=spec["source_sha256"],
                             binary_sha256=spec["artifact_digests"]["Main"], input_sha256=spec["input_sha256"],
                             expected_sha256=spec["expected_sha256"], request_sha256=spec["request_sha256"],
                             gce_samples_ns=samples[name]))
    return rows


def check_reference(rows):
    require(model.fingerprint([{k: row[k] for k in IDENTITY} for row in rows]) == REFERENCE,
            "changed size-transfer registration or native timing")
    prior = model.training()[1]
    known = {tuple(r[k] for k in SOLVER) for r in prior if r["panel"] in ("expanded", "long")}
    require(all(tuple(r[k] for k in SOLVER) in known for r in rows), "unexpected solver")
    for key in ("case", "input_sha256", "request_sha256"):
        values = {r[key] for r in rows}
        require(len(values) == len(rows) and values.isdisjoint(r[key] for r in prior), "reused " + key)


def inputs(args, rows):
    for row in rows:
        directory = getattr(args, PANELS[row["panel"]][0])
        name = row["case"].split("/", 1)[1]
        wire = gzip.decompress((directory / (name + ".json.gz")).read_bytes())
        body = json.loads(verified(wire, row["request_sha256"]))
        main, = body["binaries"]
        require(main["name"] == body["entry_point"] == "Main" and body["lang"] == row["language"],
                "wrong solver")
        binary = verified(base64.b64decode(main["data_b64"], validate=True), row["binary_sha256"])
        stdin = verified(body["stdin"].encode(), row["input_sha256"])
        verified(body["expected_stdout"].encode(), row["expected_sha256"])
        yield row, binary, stdin


def contract():
    return dict(revision.contract(), panels=list(PANELS), reference_sha256=REFERENCE, aonohako=AONOHAKO)


def capture(args, work, rows):
    meta, paired = independent.measure_pairs(args, work, inputs(args, rows), contract())
    return dict(meta=meta, rows=paired, rows_sha256=model.fingerprint(paired))


def validate(data):
    require(set(data) == {"meta", "rows", "rows_sha256"}
            and model.fingerprint(data["rows"]) == data["rows_sha256"], "changed size-transfer capture")
    rows = data["rows"]
    check_reference(rows)
    independent.validate_pairs(data["meta"], rows, contract(), (*IDENTITY, *model.native.REP_FIELDS))
    return rows


def scaling(rows, estimates):
    """Compare consecutive registered variants within a single boot and ELF.

    The variant order fixes the ratio direction before looking at timings.
    Count order only where all seven native samples separate the inputs.
    """
    groups = defaultdict(list)
    for row, ns in zip(rows, estimates, strict=True):
        groups[row["panel"], row["binary_sha256"]].append((row["variant"], row["gce_samples_ns"], ns))
    errors, stable = [], []
    within = 0
    for points in groups.values():
        for (_, a, x), (_, b, y) in pairwise(sorted(points)):
            before, after = median(a), median(b)
            left, right = y * before, x * after
            errors.append(abs(left - right) / right)
            within += abs(left - right) * 10 <= right * 3
            if max(a) < min(b) or max(b) < min(a):
                stable.append((y - x) * (after - before) > 0)
    return dict(groups=len(groups), pairs=len(errors), median_ratio_error_pct=round(100 * median(errors), 2),
                ratio_within_30pct=within, stable_order=len(stable), correct_order=sum(stable))


def score(data):
    import numpy as np

    rows = validate(data)
    prices = model.read_model()
    estimates = [model.estimate_ns(model.features(r), prices) for r in rows]
    predictions = np.asarray(estimates) / 1e6
    costs = model.native.paired_cost(rows)

    def metrics(select):
        fields = model.native.metric(rows, predictions, select)
        subset = [r for r in rows if select(r)]
        cpu = model.native.paired_cost(subset)["costs"]["all"]
        return dict({k: fields[k] for k in ("n", "median_pct", "p95_pct", "p95_ms", "within_20pct",
                                            "within_30pct", "within_30pct_or_10ms", "zero_within_10ms")},
                    cpu_v15_over_v14=cpu)

    return dict(known_solvers=len({r["binary_sha256"] for r in rows}), all=metrics(lambda r: True),
                at_most_100ms=metrics(lambda r: median(r["gce_samples_ns"]) <= 100_000_000),
                at_least_100ms=metrics(lambda r: median(r["gce_samples_ns"]) >= 100_000_000),
                by_language={k: metrics(lambda r: r["language"] == k) for k in LANGUAGES},
                by_panel={k: metrics(lambda r: r["panel"] == k) for k in PANELS},
                scaling=scaling(rows, estimates), work_changes=costs["work_changes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--capture", action="store_true")
    op.add_argument("--verify-only", action="store_true")
    for name in ("aonohako", "long", "blind", "drrun", "client", "v14"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.capture or args.verify_only:
        if None in (args.aonohako, args.long, args.blind):
            parser.error("supply --aonohako and both request directories --long and --blind")
        rows = references(args.aonohako)
        check_reference(rows)
        if args.verify_only:
            print(json.dumps(dict(reference=REFERENCE, verified=sum(1 for _ in inputs(args, rows)))))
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
