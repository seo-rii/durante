"""Check ordinary worker coverage and local timing on four more toolchains.

The worker runs the same eight inputs for every language. Record incomplete
attempts separately so a failed meter cannot improve either error or speed.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from . import default_model as model, long_worker as worker, peer, revision

ARCHIVE = model.HERE / "toolchains.json.gz"


def validate(data, *, binaries=None):
    panel = worker.cases(toolchains=True)
    samples = {case["case"]: [] for case in panel}
    rows = {}
    frozen = model.read_model()
    engine = frozen["engine"]
    installation = dict(model.RUNTIME, source_commit=model.NEW_SOURCE, client_sha256=model.NEW_CLIENT,
                        launcher_sha256=engine["drrun"], release_core_sha256=engine["core"],
                        unchanged_before_after=True)
    for case, arm, _, result, ns in worker.checked_trials(data, panel, samples, binaries, toolchains=True):
        if arm != "metered":
            continue
        name = case["case"]
        lang = case["language"]
        report = result["work_measurement"]
        family = "cpp" if lang == "C17" else "native"
        model.require("lang" not in result and "language" not in result, "unexpected language override")
        model.diagnostic(report)
        model.require(report["family"] == family and report["engine_profile"] == model.PROFILE
                      and report["dispatch_profile"] == "default"
                      and model.uint(report["client_version"], "client_version") == 1
                      and model.exact_object(report["installation"], installation), "different worker")
        row = rows[name] = dict(case, samples=samples[name], metered_ns=ns)
        if result["status"] == worker.AC:
            # Only an uninterrupted run through the normal prediction interface counts.
            row["estimated_ns"] = model.predict(dict(result, lang=lang), frozen)["estimated_cpu_ns"]
        else:
            # checked_trials accepts only the specific detach failure with correct stdout.
            model.check_keys(report, forbidden=model.OTHER_MODES | model.WRAPPER_FIELDS | {
                "instructions", "rep_entries", "rep_bytes", "unsupported_rep_entries", "rep_breakdown",
                "locality", "activity", "rep_locality", "lang", "language"})
            model.require(report.get("scope") == "process_tree_user_code"
                          and report.get("metric") == "bb_entry_app_instructions"
                          and model.uint(report.get("signals_observed"), "signals_observed") == 0
                          and model.uint(report["images"], "images") == model.uint(report["processes"], "processes") == 0
                          and report["rep_bytes_enabled"] is False
                          and report["rep_telemetry_status"] == "unavailable",
                          "unexpected partial report")
            row["failure"] = "thread_synchronization"
    return [rows[case["case"]] for case in panel]


def summarize(rows):
    usable = [r for r in rows if "estimated_ns" in r]
    stats = dict(attempts=len(rows), scored=len(usable),
                 unavailable=dict(Counter(r["failure"] for r in rows if "failure" in r)))
    if usable:
        stats["timing"] = peer.compare([{"gce_samples_ns": r["samples"]} for r in usable],
                                       [r["estimated_ns"] for r in usable])
        stats["metered_over_native"] = round(sum(r["metered_ns"] for r in usable) /
                                             sum(median(r["samples"]) for r in usable), 4)
    return stats


def score(data, *, binaries=None):
    rows = validate(data, binaries=binaries)
    return dict(local_only=True, model_sha256=model.FROZEN_SHA256, all=summarize(rows),
                languages={k: summarize([r for r in rows if r["language"] == k]) for k in worker.TOOLCHAINS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--binaries", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.pack:
        if not args.binaries or args.archive.exists():
            parser.error("supply --binaries and choose an unused archive path")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
    else:
        data = revision.read(args.archive)
    result = score(data, binaries=args.binaries)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
