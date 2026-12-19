"""Audit the historical Atlas CPU labels from local, uninstrumented GCE receipts.

Run python3 -m experiments.locality.atlas_receipts --atlas PATH on the original
archive. The seven rounds for each request share one worker and one boot.
The archived protocol, software list and guest identity bind the server and
runtime by digest. No external symlinks, executables or guest code are needed.
"""
import argparse
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path

from . import atlas_inputs, default_model as model, native_panel, observations
from .archive_panel import digest, verified
from collect import require, uint


# This receipt pins the protocol, software list, released labels and all
# twelve shard receipts (each includes the raw journal and host hashes).
CUSTODY = "012849bcce715802e90bac7bfe4476a530bd1d0d6775cd8bfa420be917b762a2"
EXECUTABLES = "1e3f32bfe918285ab5e2d28221840585f5291d9617734374dc6a78c50fd971eb"
ROUNDS = 7


def schedule(keys):
    return [sorted(keys, key=lambda k: digest(f"atlas-gce-20261209/{rep}/{k}".encode()))
            for rep in range(1, ROUNDS + 1)]


def _identity(protocol, shard, platform, boot, identity):
    host, worker = identity["host"], identity["worker"]
    require(platform["machine_type"] == protocol["machine"] == "n2d-standard-4"
            and platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
            and platform["image_id"] == protocol["image_id"] and platform["zone"] == protocol["zone"]
            and platform["oci_source_manifest_sha256"] == protocol["OCI"]
            and platform["instance_id"] == boot["instance_id"] == shard["instance_id"]
            and host["boot_id"] == boot["boot_id"] == shard["boot_id"]
            and host["models"] == [boot["cpu_model"]] == ["AMD EPYC 7B13"]
            and host["kernel"] == boot["kernel"] and host["page_size_bytes"] == boot["page_size_bytes"] == 4096
            and host["cpu1_thread_siblings"] == boot["cpu1_thread_siblings"] == "1",
            "different Atlas machine or boot")
    require(identity["ordinary"] is True and host["inherited_thp_disable"] == 0
            and identity["policy"] == {"THP_enabled": "1", "Cpus_allowed_list": "1"}
            and worker["affinity"] == host["affinity"] == protocol["affinity"] == [1]
            and worker["worker_nonce"] == shard["worker_nonce"]
            and identity["server_sha256"] == protocol["server"] and identity["runtime_sha256"] == protocol["runtime"]
            and model.fingerprint(identity["executables"]) == EXECUTABLES, "different Atlas worker")


def _terminal(raw, spec):
    require(raw.endswith(b"\n\n"), "incomplete Atlas SSE")
    events = []
    for event in raw[:-2].split(b"\n\n"):
        kind, data = event.split(b"\ndata: ")
        events.append((kind, model.decode_report(data)))
    accepted, start, *logs, terminal = events
    require(accepted[0] == start[0] == b"event: progress" and accepted[1]["stage"] == "accepted"
            and start[1]["stage"] == "start" and accepted[1]["request_id"] == start[1]["request_id"]
            and terminal[0] == b"event: result", "wrong Atlas event order")
    stdout = []
    for kind, log in logs:
        require(kind == b"event: log" and isinstance(log["chunk"], str)
                and (log["stream"] == "stdout" or (log["stream"] == "stderr" and spec["language"] == "JAVA21")),
                "unexpected Atlas log")
        if log["stream"] == "stdout":
            stdout.append(log["chunk"])
    require(digest("".join(stdout).encode()) == spec["expected_stdout_sha256"] == spec["expected_sha256"],
            "wrong Atlas stdout")
    result = terminal[1]
    require(set(result) == {"status", "exit_code", "verdict_source", "memory_kb", "cpu_accounting",
                            "time_ms", "wall_time_ms", "process_cpu_time_ms", "cpu_time_ns", "cpu_time_ms"}
            and result["status"] == "Accepted" and result["verdict_source"] == "stdout"
            and uint(result["exit_code"], "exit") == 0
            and uint(result["time_ms"], "elapsed") == uint(result["wall_time_ms"], "wall"),
            "incomplete or instrumented Atlas result")
    # cpu_sample verifies ceil-ms, peak selection and user + system minus
    # the supervisor's wait baseline. Never price wall or process_cpu_time_ms.
    source, ns, _ = observations.cpu_sample(result)
    require(source == "wait_rusage", "Atlas result is not a final wait4 reading")
    return ns


def _journal(stream, order, shard, cases, labels):
    plan = ((rep, key) for rep, keys in enumerate(order, 1) for key in keys)
    for ordinal, ((rep, key), line) in enumerate(zip(plan, stream, strict=True), 1):
        event = model.decode_report(line)
        spec, label = cases[key], labels[key]
        require(uint(event["ordinal"], "ordinal") == ordinal and uint(event["rep"], "round") == rep
                and event["case_id"] == spec["case_id"] == label["case_id"]
                and event["request_sha256"] == label["request_sha256"] == key
                and event["boot_id"] == label["boot_id"] == shard["boot_id"]
                and event["worker_nonce"] == label["worker_nonce"] == shard["worker_nonce"]
                and label["shard"] == shard["shard"], "misattributed Atlas trial")
        require(event["valid"] is True and event["error"] is None and uint(event["http"], "HTTP") == 200
                and event["kind"].split(";", 1)[0] == "text/event-stream", "invalid Atlas response")
        raw = verified(event["response_body"].encode(), event["sse_sha256"])
        require(_terminal(raw, spec) == uint(label["samples_ns"][rep - 1], "sample"), "wrong Atlas CPU label")


def verify(root: Path, rows):
    """Join the pinned native rows to the raw results in the full mixed-language schedule."""
    root = Path(root).resolve()
    base = root / "reference"

    def read(path, sha=None):
        require(path.resolve().is_relative_to(root), "Atlas evidence outside archive")
        raw = path.read_bytes()
        return verified(raw, sha) if sha is not None else raw

    def doc(path, sha=None):
        return model.decode_report(read(path, sha))

    require(model.fingerprint(rows) == atlas_inputs.REFERENCE, "different native Atlas reference")
    native = {row["request_sha256"]: row for row in rows}
    receipt = doc(base / "custody-receipt.json", CUSTODY)
    protocol = doc(base / "protocol.json", receipt["protocol_sha256"])
    software = doc(base / "software.json", receipt["software_sha256"])
    files = software["guest_files"]
    require(software["registration_sha256"] == receipt["protocol_sha256"]
            and files["aonohako"] == protocol["server"] and files["runtime.tar.gz"] == protocol["runtime"]
            and receipt["labels_sha256"] == native_panel.REFERENCES["atlas"]
            and protocol["reps"] == ROUNDS and protocol["registered_total"] == receipt["registered"] == 3418
            and protocol["target_count"] == receipt["accepted_wait4"] == 3418 * ROUNDS and not receipt["missing"]
            and set(protocol["shards"]) == receipt["shard_receipts"].keys(), "different Atlas acquisition")
    for name in ("guest.py", "packet.py", "entry.sh"):
        read(base / name, files[name])
    published = doc(base / "released-labels.json", receipt["labels_sha256"])["reference"]
    enrolled, workers, boots, counts = set(), set(), {}, Counter()
    for name, sha in receipt["shard_receipts"].items():
        shard = doc(base / "shards" / (name + ".json"), sha)
        out, lease = base / shard["outputs"], base / shard["lease"]
        identity = doc(out / "identity.json", shard["identity_sha256"])
        _identity(protocol, shard, doc(lease / "platform.json", shard["platform_sha256"]),
                  doc(lease / "boot-key.json"), identity)
        instance, boot, worker = (shard[k] for k in ("instance_id", "boot_id", "worker_nonce"))
        require(shard["shard"] == name and worker not in workers and boots.setdefault(instance, boot) == boot,
                "reused Atlas worker or changed boot")
        workers.add(worker)

        specs = doc(root / "manifests" / (name + ".json"), shard["manifest_sha256"])["rows"]
        cases = {r["request_sha256"]: r for r in specs}
        labels = doc(base / "custody" / (name + ".json"), shard["labels_sha256"])
        seal, summary = doc(out / "input-seal.json", shard["input_seal_sha256"]), doc(out / "guest-summary.json")
        order = schedule(cases)
        schedule_hash = digest((json.dumps(order, separators=(",", ":")) + "\n").encode())
        require(len(specs) == len(cases) == shard["registered"] == seal["cases"] == summary["registered"]
                and cases.keys() == labels.keys() and enrolled.isdisjoint(cases)
                and all(x["manifest_sha256"] == shard["manifest_sha256"] and x["schedule_sha256"] == schedule_hash
                        for x in (seal, summary, identity, shard))
                and len(specs) * ROUNDS == shard["runs"] == shard["accepted"] == shard["wait4_valid"]
                == summary["attempts"] == summary["valid"] and summary["invalid"] == []
                and shard["missing"] == shard["errors"] == 0 and shard["raw_sha256"] == summary["raw_sha256"],
                "incomplete Atlas shard or changed schedule")
        enrolled.update(cases)
        for key, spec in cases.items():
            label = labels[key]
            samples = label["samples_ns"]
            require(label == published[key] and len(samples) == ROUNDS and sorted(samples)[3] == label["median_ns"],
                    "changed published Atlas sample")
            if spec["language"] in ("CPP20", "RUST2024"):
                row = native[key]
                require(row["shard"] == name and row["case"] == spec["case_id"] and row["gce_samples_ns"] == samples
                        and spec["artifact_digests"] == {"Main": row["binary_sha256"]}
                        and all(row[k] == spec[k] for k in ("language", "panel", "problem", "source_sha256",
                                                            "input_sha256", "expected_sha256")),
                        "different Atlas solver, input or label")
                counts[spec["panel"]] += 1
        with gzip.GzipFile(fileobj=BytesIO(read(out / "raw.jsonl.gz", shard["raw_sha256"]))) as stream:
            _journal(stream, order, shard, cases, labels)
    require(enrolled == published.keys() and len(enrolled) == receipt["registered"]
            and len(workers) == 12 and len(boots) == len(set(boots.values())) == receipt["temporary_instances"] == 4
            and counts == {"legacy": 614, "new": 1536} and len(native) == len(rows) == atlas_inputs.COUNT,
            "incomplete Atlas coverage")
    return dict(boots=len(boots), workers=len(workers), registered=len(enrolled), trials=len(enrolled) * ROUNDS,
                native=len(rows), native_trials=len(rows) * ROUNDS, panels=dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.atlas, [row for row, _ in atlas_inputs.registrations(args.atlas)])))
