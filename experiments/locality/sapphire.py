"""Pair the 40 long development inputs with their Intel GCE replays.

Rebuild the compact native labels from a local Aonohako history. The summary
supplies one existing development prediction per request for both processors.
Milan labels participated in development, including penalty selection.
"""
import argparse
from collections import Counter
import gzip
from io import BytesIO
import json
import lzma
from pathlib import Path
from statistics import median
import tarfile

from . import default_model as model, long_worker, native_panel, peer, reference_screen, revision
from .archive_panel import digest, git, verified
from collect import require, uint

ARCHIVE = model.HERE / "sapphire.json.gz"
AONOHAKO = "ae1322612ad40fa664bdf4edc35f8c041a68d5e7"
MILAN = "docs/durante/component-long-mixed100/"
SAPPHIRE = "docs/durante/component-sapphire-clock/"
EVIDENCE = {"milan": "5b3d2b42c220228563adb0790094354bd1357c9fd7e6bc325e7ff00f1ec72900",
            "sapphire": "fd5c3e801c7af8a63e1e1976e663e03e6336969f89468b4e5568ee1d8c49de83"}
MANIFEST = native_panel.MANIFESTS["long"]
ARTIFACTS = "d16b17e7442bdaca8a604386bf1a283fdd22e0d98e96bebc6ec5457e66ae4d38"
REFERENCE = "aed3fdc8c591cbbbae97739cd895efdc52a8799fd831ae5fa2e0a9097302d820"


def schedule(names, registration, *, intel):
    require(registration["case_order"] == names and registration["gce_repeats"] == 7,
            "different GCE requests or repetitions")
    # Milan kept the manifest order. Intel used a separately shuffled order each round.
    for rep in range(1, 8):
        order = names
        if intel:
            seed = registration["gce_order"]
            order = sorted(names, key=lambda name: digest(f"{seed}/{rep}/{name}".encode()))
        yield from ((rep, name) for name in order)


def receipt(trial, frame, spec):
    """Check the ordinary terminal response and exact stdout, including multi-chunk logs."""
    raw = verified(frame["response_body"].encode(), trial["sse_sha256"])
    require(frame["ordinal"] == trial["ordinal"] and len(raw) == trial["sse_bytes"]
            and trial["expected_sha256"] == spec["expected_sha256"], "different GCE receipt")
    chunks = []
    *events, last = raw.rstrip(b"\n").split(b"\n\n")
    for event in events:
        if event.startswith(b"event: progress\n"):
            continue
        kind, payload = event.split(b"\ndata: ")
        require(kind == b"event: log", "unexpected GCE event")
        log = json.loads(payload, object_pairs_hook=model.unique)
        require(log["stream"] == "stdout", "unexpected GCE stderr")
        chunks.append(log["chunk"])
    kind, payload = last.split(b"\ndata: ")
    require(kind == b"event: result", "missing GCE result")
    result = json.loads(payload, object_pairs_hook=model.unique)
    stdout = "".join(chunks)
    require(digest(stdout.encode()) == trial["stdout_sha256"] == spec["expected_sha256"]
            and len(stdout.encode()) == trial["stdout_bytes"] and result.get("stdout", stdout) == stdout
            and not result.get("stderr") and not result.get("stderr_truncated")
            and not any(k.startswith(("work_measurement", "cpu_time_sampling", "cpu_time_normalization",
                                      "raw_cpu_time")) for k in result), "wrong GCE output or metering")
    cpu = result["cpu_accounting"]
    case = dict(case=trial["case"], expected_stdout=stdout)
    ns = long_worker.receipt(case, "ordinary", 20_000, dict(result, stdout=stdout))
    require(ns == trial["cpu_ns"] == cpu["wait_target_ns"] and cpu == trial["accounting"]
            and all(cpu[k] == trial[k] for k in ("wait_user_ns", "wait_system_ns", "rusage_baseline_ns",
                                                 "selected_source")), "different GCE accounting")


def acquisition(repo, host, names, cases):
    intel = host == "sapphire"
    study, folder, suffix, codec = ((SAPPHIRE, "", ".gz", gzip) if intel else (MILAN, "gce/", ".xz", lzma))
    platform_name, cpu = (("Intel Sapphire Rapids", "Intel(R) Xeon(R) Platinum 8481C CPU @ 2.70GHz")
                          if intel else ("AMD Milan", "AMD EPYC 7B13"))
    index = json.loads(verified(git(repo, study + "evidence/sha256.json", AONOHAKO), EVIDENCE[host]))

    def read(name):
        raw = git(repo, study + "evidence/" + folder + name, AONOHAKO)
        return verified(raw, index[folder + name])

    identity, platform = (json.loads(read(key + ".json")) for key in ("identity", "platform"))
    reg = json.loads(verified(git(repo, study + "registration.json", AONOHAKO), identity["registration_sha256"]))
    kernel, worker = identity["kernel"], identity["worker"]
    shared = ("server_sha256", "runtime_bundle_sha256", "request_manifest_sha256")
    require(platform["cpu_platform"] == platform_name and platform["threads_per_core"] == 1
            and kernel["models"] == [cpu] and kernel["affinity"] == worker["affinity"] == [1]
            and kernel["cpu1_thread_siblings"] == "1" and kernel["boot_id"] == identity["boot_id"]
            and identity["runtime"] == "ordinary" and platform["source"] == identity["freeze"]
            and platform["registration_sha256"] == identity["registration_sha256"]
            and platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and identity["guest_sha256"] == reg["guest_sources"]["gce_guest.py"]
            and reg["request_manifest_sha256"] == MANIFEST and all(identity[k] == reg[k] for k in shared),
            "wrong host or GCE registration")
    order = list(schedule(names, reg, intel=intel))
    if intel:
        verified("".join(f"{rep}/{name}\n" for rep, name in order).encode(), reg["rounds_sha256"])
    lines = codec.decompress(read("trials.jsonl" + suffix)).splitlines()
    # Check both journals against exactly the same native request manifest.
    samples = native_panel.registered_samples(cases, lines, MANIFEST)
    bindings = (*shared, "freeze", "registration_sha256", "boot_id")
    with codec.open(BytesIO(read("raw-sse.jsonl" + suffix))) as frames:
        for i, ((rep, name), trial, line) in enumerate(zip(order, map(json.loads, lines), frames, strict=True), 1):
            require((trial["ordinal"], trial["rep"], trial["case"]) == (i, rep, name)
                    and trial["worker_nonce"] == worker["worker_nonce"]
                    and all(trial[k] == identity[k] for k in bindings), "different GCE trial or worker")
            if name in cases:
                receipt(trial, json.loads(line), cases[name])
    common = {k: reg[k] for k in (*shared, "image", "raw_watchdog_ms", "wall_time_ms", "memory_mb")}
    return samples, dict(common, kernel=kernel["kernel"], executables=identity["executables"])


def references(repo):
    manifest = json.loads(verified(git(repo, MILAN + "request-manifest.json", AONOHAKO), MANIFEST))
    names = [r["case_id"] for r in manifest["cases"]]
    cases = {r["case_id"]: r for r in manifest["cases"] if r["language"] in ("CPP20", "RUST2024")}
    require(len(names) == len(set(names)) == 100 and len({r["input_sha256"] for r in cases.values()}) == 40
            and Counter(r["language"] for r in cases.values()) == {"CPP20": 20, "RUST2024": 20},
            "wrong long cohort")
    packet = verified(git(repo, MILAN + "artifacts.tar.gz", AONOHAKO), ARTIFACTS)
    with tarfile.open(fileobj=BytesIO(packet), mode="r:gz") as archive:
        binaries = {source: digest(archive.extractfile(source + "/Main").read())
                    for source in {r["source_sha256"] for r in cases.values()}}
    milan, original = acquisition(repo, "milan", names, cases)
    sapphire, second = acquisition(repo, "sapphire", names, cases)
    require(original == second, "different runtime, kernel or server")
    rows = []
    for name, spec in sorted(cases.items()):
        binary = binaries[spec["source_sha256"]]
        require(spec["artifact_digests"] == {"Main": binary}, "different registered ELF")
        fields = ("problem", "language", "request_sha256", "input_sha256", "source_sha256", "expected_sha256")
        rows.append(dict(case=name, panel="long", binary_sha256=binary, gce_samples_ns=milan[name],
                         sapphire_samples_ns=sapphire[name], **{k: spec[k] for k in fields}))
    return dict(aonohako=AONOHAKO, manifest_sha256=MANIFEST, evidence_sha256=EVIDENCE, rows=rows)


def validate(data):
    require(model.fingerprint(data) == REFERENCE, "different paired GCE evidence")
    return data["rows"]


def paired(rows, estimates):
    """Integer intersections for one common estimate and opposite whole-ms verdicts."""
    counts = dict(n=0, both_within_20pct=0, both_within_30pct=0, incompatible_20pct=0, incompatible_30pct=0)
    milan_faster = sapphire_faster = 0
    for row, ns in zip(rows, estimates, strict=True):
        a, b = row["gce_samples_ns"], row["sapphire_samples_ns"]
        low, high = sorted((median(a), median(b)))
        counts["n"] += 1
        for pct in (20, 30):
            minimum = ((100 - pct) * high + 99) // 100
            maximum = (100 + pct) * low // 100
            counts[f"incompatible_{pct}pct"] += minimum > maximum
            counts[f"both_within_{pct}pct"] += minimum <= ns <= maximum
        milan_faster += reference_screen.whole_ms_gap(max(a), min(b))
        sapphire_faster += reference_screen.whole_ms_gap(max(b), min(a))
    counts["separable_limits"] = dict(n=milan_faster + sapphire_faster, milan_faster=milan_faster,
                                      sapphire_faster=sapphire_faster)
    return counts


def score(data, rows, estimates):
    """Reuse the paired problem-fold predictions supplied by the development summary."""
    registered = {r["case"]: r for r in validate(data)}
    matched, predictions = [], []
    for row, ns in zip(rows, estimates, strict=True):
        if row["panel"] != "long":
            continue
        pair = registered.pop(row["case"], None)
        require(pair and all(pair[k] == row[k] for k in model.native.IDENTITY), "different Milan input or timings")
        matched.append(pair)
        predictions.append(uint(ns, "development estimate"))
    require(not registered, "missing long inputs")
    intel = [dict(r, gce_samples_ns=r["sapphire_samples_ns"]) for r in matched]
    return dict(scope="One problem-fold prediction per input. Milan timings are development data.",
                milan=peer.compare(matched, predictions), sapphire=peer.compare(intel, predictions),
                milan_as_sapphire=peer.compare(intel, [median(r["gce_samples_ns"]) for r in matched]),
                paired=paired(matched, predictions))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aonohako", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    data = references(args.aonohako)
    rows = validate(data)
    if args.archive.exists():
        validate(revision.read(args.archive))
    else:
        revision.write(args.archive, data)
    print(json.dumps(dict(reference=REFERENCE, verified=len(rows))))


if __name__ == "__main__":
    main()
