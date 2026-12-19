"""Replay the ordinary Milan worker journals of four Aonohako corpus panels."""
from collections import Counter
import gzip
from hashlib import sha256
from io import BytesIO
import json
import lzma
from pathlib import Path
from statistics import median

from . import default_model as model, long_worker, sapphire
from .archive_panel import digest, git, verified
from .component_holdout import AONOHAKO
from collect import require, uint

# Each evidence index binds the boot, the frozen registration and both
# GCE journals. Only the GCE entries are read.
INDEX = {
    "component-corpus100": "30722b690f047a3932f931d6e79616bd69c2fa03ec227cd663337493ea8e2b83",
    "component-corpus100-validation": "d720fc8ba4a3643a543cea10845a6e140fb7e549f5c2b4240e3f125572802dbe",
    "component-corpus100-confirmation": "d2d73ef59426e3d339e422938d46eae9e838a687d132bb1afa21a0853d218a6c",
    "component-corpus100-startup": "48c1f21d494befccf3a0e0f072ec56df32b43f4f0c66ee8418e405df10a8bc7c",
}


def journal(read, hashes, encodings, name):
    # The startup panel replaced the two gzip files with lossless XZ
    # versions. Its audit still names the original gzip SSE.
    path = "gce/" + name + (".xz" if encodings else ".gz")
    raw = read(path)
    if name == "raw-sse.jsonl":
        original = encodings[path]["input_gzip_sha256"] if encodings else digest(raw)
        require(original == hashes[name + ".gz"], "different original SSE journal")
    checksum = sha256()
    with (lzma if encodings else gzip).open(BytesIO(raw)) as stream:
        for line in stream:
            checksum.update(line)
            yield model.decode_report(line)
    if encodings:
        require(checksum.hexdigest() == encodings[path]["uncompressed_sha256"], "different expanded GCE journal")
    if name == "trials.jsonl":
        require(checksum.hexdigest() == hashes[name], "different GCE trial digest")


def receipt(trial, frame, spec, expected, reg):
    """Bind the worker trial to the original log chunks and final CPU observation."""
    raw = frame["response_body"].encode()
    require(uint(frame["ordinal"], "ordinal") == expected["ordinal"] and raw.endswith(b"\n\n"),
            "misordered or incomplete GCE response")
    events = []
    for event in raw[:-2].split(b"\n\n"):
        kind, data = event.split(b"\ndata: ")
        events.append((kind, model.decode_report(data)))
    start, running, *logs, last = events
    require(start[0] == running[0] == b"event: progress" and start[1]["stage"] == "accepted"
            and running[1]["stage"] == "start" and start[1]["request_id"] == running[1]["request_id"]
            and last[0] == b"event: result", "unexpected GCE event order")
    chunks = {"stdout": [], "stderr": []}
    for kind, data in logs:
        require(kind == b"event: log" and data["stream"] in chunks and isinstance(data["chunk"], str),
                "unexpected GCE log")
        chunks[data["stream"]].append(data["chunk"])
    text = "".join(chunks["stdout"])
    stdout, stderr = text.encode(), "".join(chunks["stderr"]).encode()
    result = last[1]
    require(set(result) == {"status", "time_ms", "wall_time_ms", "cpu_time_ms", "cpu_time_ns", "cpu_accounting",
                            "process_cpu_time_ms", "memory_kb", "exit_code", "verdict_source"}
            and uint(result["time_ms"], "elapsed") == uint(result["wall_time_ms"], "wall") <= reg["wall_time_ms"]
            and digest(stdout) == spec["expected_sha256"] and len(stdout) <= reg["stdout_capture_bytes"]
            and (not stderr or spec["language"] == "JAVA21"), "wrong ordinary output or mode")
    # The request contains the raw watchdog. The registration also sets
    # a separate, shorter acceptance limit. Neither comes from wall time.
    case = dict(case=spec["case_id"], expected_stdout=text)
    ns = long_worker.receipt(case, "ordinary", reg["raw_watchdog_ms"], dict(result, stdout=text))
    cpu = result["cpu_accounting"]
    require(cpu["selected_source"] == "wait_rusage" and ns <= reg["accepted_limit_ms"] * 1_000_000,
            "unexpected reference CPU source or deadline")
    expected = dict(expected, case=spec["case_id"], language=spec["language"], artifacts=spec["artifact_digests"],
                    request_sha256=spec["request_sha256"], input_sha256=spec["input_sha256"],
                    expected_sha256=spec["expected_sha256"], stdout_sha256=spec["expected_sha256"],
                    stdout_bytes=len(stdout), stderr_sha256=digest(stderr), stderr_bytes=len(stderr),
                    stdout_truncated=None, stderr_truncated=None, sse_bytes=len(raw), sse_sha256=digest(raw),
                    mode="ordinary", valid=True, status="Accepted", verdict_source="stdout", exit_code=0,
                    wall_time_ms=result["wall_time_ms"], cpu_ns=ns, accounting=cpu, selected_source="wait_rusage",
                    wait_user_ns=cpu["wait_user_ns"], wait_system_ns=cpu["wait_system_ns"],
                    rusage_baseline_ns=cpu["rusage_baseline_ns"])
    require(model.exact_object(trial, expected), "different worker, request, output or CPU accounting")
    return ns


def samples(sources: Path, panel: str, reg: dict, cases: list):
    """Check all 700 launches, retaining the seven native readings per C++ and Rust input."""
    require(panel in INDEX and reg["study"] == panel, "different corpus panel")
    root = f"docs/durante/{panel}/evidence/"
    index = model.decode_report(verified(git(sources, root + "sha256.json", AONOHAKO), INDEX[panel]))

    def read(path):
        return verified(git(sources, root + path, AONOHAKO), index[path])

    audit = model.decode_report(read("gce/audit.json"))
    hashes = audit["receipts_sha256"]

    def gce(name):
        return model.decode_report(verified(read("gce/" + name), hashes[name]))

    host, identity, summary = map(gce, ("platform.json", "identity.json", "summary.json"))
    creation, removed = gce("creation.json"), gce("independent-deletion.json")
    kernel, worker = identity["kernel"], identity["worker"]
    # The caller has checked the two registration files. Bind their identities
    # to the archived host without interpreting any old pricing parameters.
    manifest = (json.dumps(dict(cases=cases), sort_keys=True, indent=2) + "\n").encode()
    binding = dict(registration_sha256=host["registration_sha256"], freeze=host["source"], boot_id=kernel["boot_id"],
                   server_sha256=reg["server_sha256"], runtime_bundle_sha256=reg["runtime_bundle_sha256"],
                   request_manifest_sha256=digest(manifest))
    inputs = audit["input_hashes"]
    require(host["cpu_platform"] == "AMD Milan" and host["machine_type"] == "n2d-standard-4"
            and host["threads_per_core"] == 1 and kernel["models"] == ["AMD EPYC 7B13"]
            and kernel["affinity"] == worker["affinity"] == [1] and kernel["cpu1_thread_siblings"] == "1"
            and host["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and identity["runtime"] == "ordinary" and identity["guest_sha256"] == reg["guest_sources"]["gce_guest.py"]
            and identity["raw_watchdog_ms"] == reg["raw_watchdog_ms"] == 12000 and reg["accepted_limit_ms"] == 6000
            and all(creation[k] == host[k] for k in ("name", "source", "zone", "registration_sha256"))
            and all(removed[k] == host[k] for k in ("name", "instance_id", "disk_id"))
            and removed["private_key_removed"] is True and removed["results"] == {"instances": 404, "disks": 404}
            and inputs["registration.json"] == binding["registration_sha256"]
            and inputs["manifest.json"] == reg["request_manifest_sha256"] == binding["request_manifest_sha256"]
            and inputs["aonohako"] == reg["server_sha256"]
            and inputs["runtime.tar.gz"] == reg["runtime_bundle_sha256"]
            and all(inputs[k] == v for k, v in reg["guest_sources"].items())
            and all(obj[k] == v for obj in (identity, summary, audit) for k, v in binding.items())
            and summary["worker_nonce"] == audit["worker_nonce"] == worker["worker_nonce"]
            and summary["completed"] == audit["rows"] == 700 and summary["failed"] == 0
            and audit["qualifying_cases"] == 100, "different Milan acquisition")
    specs = {c["case_id"]: c for c in cases}
    native = {k: c for k, c in specs.items() if c["language"] in ("CPP20", "RUST2024")}
    require(len(specs) == len(cases) == 100 and len({c["input_sha256"] for c in cases}) == 100
            and Counter(c["language"] for c in native.values()) == {"CPP20": 25, "RUST2024": 15},
            "different corpus cohort")
    order = sapphire.schedule(list(specs), reg, intel=False)
    encodings = model.decode_report(read("journal-encodings.json")) if "journal-encodings.json" in index else None
    trials, frames = (journal(read, hashes, encodings, name) for name in ("trials.jsonl", "raw-sse.jsonl"))
    readings = {name: [] for name in specs}
    for ordinal, ((rep, name), trial, frame) in enumerate(zip(order, trials, frames, strict=True), 1):
        expected = dict(binding, ordinal=ordinal, rep=rep, worker_nonce=worker["worker_nonce"])
        readings[name].append(receipt(trial, frame, specs[name], expected, reg))
    require(all(median(times) == audit["medians"][name]["cpu_ns"] for name, times in readings.items()),
            "different reference median")
    return {name: readings[name] for name in native}
