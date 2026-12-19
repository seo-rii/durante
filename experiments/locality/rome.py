"""Check ordinary v15 transfer to six historical AMD Rome C++ requests.

The three successive rounds used one guest and the same six inputs.
The final six readings per input also supplied the historical boundary
study and are included in the full set of eighteen.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile

from . import default_model as model, independent, peer, revision, validation
from .archive_panel import verified
from collect import require, uint

ARCHIVE = model.HERE / "rome.json.gz"
DOCUMENT = "docs/durante/gce-cpp20-v7-qualification.json"
QUALIFICATION = "7e49d5dac361a59a6a34159caa51339ee72ece69c61a187bbd8c7fe1e010d5bd"
ROUNDS = ("baseline-gce", "split-prior", "split-gce")
HASHES = ("source_sha256", "binary_sha256", "input_sha256", "expected_sha256")
IDENTITY = (*model.native.IDENTITY, "expected_sha256", "limits")
# Original order, executable and I/O digests, eighteen native readings,
# and both nominal limits with their unanimous native verdicts.
REFERENCE = "f9ce87e443bdacb9aefe7905e34e2f366a211125e7c35695a76da7907377b001"


def native_time(result, *, timeout=False):
    cpu = result["cpu_accounting"]
    ns = uint(result["cpu_time_ns"], "native CPU")
    user = uint(cpu["wait_user_ns"], "user CPU")
    system = uint(cpu["wait_system_ns"], "system CPU")
    baseline = uint(cpu["rusage_baseline_ns"], "baseline")
    excluded = ("work_measurement", "raw_cpu_time", "cpu_time_sampling", "cpu_time_normalization")
    require(cpu["selected_source"] == "wait_rusage" and ns > uint(cpu["process_clock_peak_ns"], "peak")
            and ns == uint(cpu["wait_target_ns"], "wait CPU") == user + system - baseline
            and uint(result["cpu_time_ms"], "CPU milliseconds") == (ns + 999_999) // 1_000_000
            and not any(k.startswith(excluded) for k in result), "invalid Rome CPU accounting")
    if timeout:
        require(result["status"] == "Time Limit Exceeded" and result["verdict_source"] == "cpu_time",
                "unexpected Rome cutoff")
    else:
        require(result["status"] == "Accepted" and result["verdict_source"] == "stdout"
                and uint(result["exit_code"], "exit code") == 0, "unexpected Rome completion")
    return ns


def verify_boundaries(root, report):
    # Score each requested limit once. Censored HTTP replays supply verdicts
    # only, separate from the native timings in the three acquisition rounds.
    limits = {name: [] for name in report["external_workloads"]}
    order = ((name, label) for name in limits for label in ("low", "high"))
    for (name, label), pair in zip(order, report["online_observed_native_boundaries"]["pairs"], strict=True):
        limit = uint(pair["nominal_ms"], "Rome limit")
        statuses = pair["observed_native_statuses"]
        require(pair["workload_id"] == name and pair["boundary"] == label
                and limit > (limits[name][-1]["limit_ms"] if limits[name] else 0)
                and len(statuses) == 3 and len(set(statuses)) == 1, "invalid Rome boundary")
        timeout = statuses[0] == "Time Limit Exceeded"
        replies = zip(statuses, pair["response_sha256"], pair["cpu_time_ns"], pair["verdict_sources"], strict=True)
        for i, (status, digest, ns, source) in enumerate(replies, 1):
            raw = (root / "native-boundary-result" / f"{name}-{label}-{i}.json").read_bytes()
            result = json.loads(verified(raw, digest))
            actual = native_time(result, timeout=timeout)
            require(result["status"] == status and result["verdict_source"] == source and actual == ns
                    and (actual > limit * 1_000_000) == timeout, "inconsistent Rome response")
        limits[name].append(dict(boundary=label, limit_ms=limit, native_timeout=timeout))
    return limits


def check_reference(rows):
    require(model.fingerprint([{k: r[k] for k in IDENTITY} for r in rows]) == REFERENCE,
            "changed Rome registration or native readings")


def payload(spec, workload, binary):
    case, = workload["cases"]
    require(workload["id"] == spec["case"] and case["scale"] == 1, "different Rome input")
    verified(workload["source"].encode(), spec["source_sha256"])
    verified(case["expected_stdout"].encode(), spec["expected_sha256"])
    stdin = verified(case["input"].encode(), spec["input_sha256"])
    return spec, verified(binary, spec["binary_sha256"]), stdin


def registered(args):
    doc = json.loads(verified((args.aonohako / DOCUMENT).read_bytes(), QUALIFICATION))
    host = doc["environment"]
    require(host["cpu_platform"] == "AMD Rome" and host["guest_cpu_model"] == "AMD EPYC 7B12"
            and host["threads_per_core"] == 1 and host["container_cpuset"] == [1]
            and not host["cpu_normalization"] and not host["native_short_case_sampling"], "different Rome host")
    manifest = doc["protocol"]["combined_manifest_sha256"]
    corpus = json.loads(verified((args.reference / "bundle/combined.json").read_bytes(), manifest))
    limits = verify_boundaries(args.reference, doc)
    # v7 recorded the component digests and verdicts, without a wire digest.
    rows = [dict(panel="rome", case=name, problem=name, language="CPP20", request_sha256=None,
                 gce_samples_ns=[], limits=limits[name], **{k: fields[k] for k in HASHES})
            for name, fields in doc["external_workloads"].items()]
    for label in ROUNDS:
        entry = doc["frozen_external_rounds"][label]
        path = args.reference / label / "collection/dataset.json"
        data = json.loads(verified(path.read_bytes(), entry["dataset_sha256"]))
        require(data["complete"] and not data["smoke"] and data["repetitions"] == 3
                and data["environment"]["cpu_model"] == host["guest_cpu_model"]
                and data["runtime_image"] == doc["software"]["runtime_oci_index"]
                and data["runner_sha256"] == doc["software"]["reference_binary_sha256"]
                and data["corpus_sha256"] == manifest and data["frozen_policy_sha256"] == entry["policy_sha256"]
                and data["source_language"] == corpus["language"] == "CPP20", "different Rome acquisition")
        order = ((row, rep) for row in rows for rep in (1, 2, 3))
        for (row, rep), sample in zip(order, data["samples"], strict=True):
            require(sample["workload_id"] == row["case"] and sample["repetition"] == rep
                    and sample["scale"] == 1 and sample["split"] == "validation"
                    and all(sample[k] == row[k] for k in HASHES), "different Rome triplet")
            readings = [native_time(sample[k]) for k in ("native_before", "native_after")]
            require(entry["cases"][row["case"]]["runs"][rep - 1][:3] == [rep, *readings],
                    "different published Rome timing")
            row["gce_samples_ns"].extend(readings)
    check_reference(rows)
    return [payload(row, w, (args.binaries / row["case"] / "Main").read_bytes())
            for row, w in zip(rows, corpus["workloads"], strict=True)]


def contract():
    return dict(revision.contract(), panels=["rome"], reference_sha256=REFERENCE,
                qualification_sha256=QUALIFICATION, rounds=list(ROUNDS))


def validate(data):
    require(set(data) == {"meta", "rows", "rows_sha256"}
            and model.fingerprint(data["rows"]) == data["rows_sha256"], "changed Rome capture")
    rows = data["rows"]
    independent.validate_pairs(data["meta"], rows, contract(), (*IDENTITY, *model.native.REP_FIELDS))
    check_reference(rows)
    return rows


def score(data):
    rows = validate(data)
    estimates = validation.times(rows, {"ordinary": model.read_model()})["ordinary"]
    decisions = [(limit["native_timeout"], ns > limit["limit_ms"] * 1_000_000)
                 for row, ns in zip(rows, estimates, strict=True) for limit in row["limits"]]
    split = [dict(r, gce_samples_ns=r["gce_samples_ns"][-6:]) for r in rows]
    costs = model.native.paired_cost(rows)
    return dict(all=peer.compare(rows, estimates), split_gce=peer.compare(split, estimates),
                deadlines=model.verdict_errors(decisions),
                cpu_v15_over_v14=costs["costs"]["all"], work_changes=costs["work_changes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--verify-only", action="store_true")
    for key in ("aonohako", "reference", "binaries", "drrun", "client", "v14"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.capture or args.verify_only:
        if None in (args.aonohako, args.reference, args.binaries):
            parser.error("supply --aonohako --reference --binaries")
        inputs = registered(args)
        if args.verify_only:
            print(json.dumps(dict(reference=REFERENCE, verified=len(inputs),
                                  deadlines=sum(len(spec["limits"]) for spec, _, _ in inputs))))
            return
        if (None in (args.drrun, args.client, args.v14) or args.cpu not in os.sched_getaffinity(0)
                or args.timeout <= 0 or args.archive.exists()):
            parser.error("supply --drrun --client --v14 --cpu, positive timeout and a new --archive")
        with tempfile.TemporaryDirectory() as tmp:
            meta, rows = independent.measure_pairs(args, Path(tmp), inputs, contract())
        data = dict(meta=meta, rows=rows, rows_sha256=model.fingerprint(rows))
        validate(data)
        revision.write(args.archive, data)
    else:
        data = revision.read(args.archive)
    print(json.dumps(score(data), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
