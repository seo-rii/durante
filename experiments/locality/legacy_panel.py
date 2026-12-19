"""Verify complete native subsets of three previously registered GCE panels.

Use the historical manifest for source identities, and the original request
bytes for the ELF, stdin and expected stdout. Every measurement comes from
the study's own ordinary reference. No timing-based filters are applied.
"""
import base64
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from .archive_panel import check, digest, exclusions, verified


# SHA-256 over the concatenation of the four raw SHA-256 values in FILES order.
FILES = ("manifest.json", "identity.json", "platform.json", "raw.jsonl.gz")
PANELS = {
    "counter": ("532879d2a54ab671e9f1114ff0236ba93159e06e6c3ceec5e395c6234bd0834f", 16),
    "observer": ("82c98b7ee45e1b24a4a62ca973be453609bb043db001f7760780b9b6899a373b", 32),
    "paired": ("07e380eae69022b2fb34948d180b347d4fe4fcae20a1f56fe5f3aed81b9b7f2a", 16),
}
PRIOR41 = "c47dc550d2bac95eae97e335df37d2daf8ae6bed74b573a12a05ef2c6c3819c2"


def prior_exclusions(existing, prior):
    used = exclusions(Path(existing))
    rows = [[r[k] for k in used] for r in prior]
    verified(json.dumps(sorted(rows), separators=(",", ":")).encode(), PRIOR41)
    for key, values in zip(used, zip(*rows)):
        used[key].update(values)
    return used


def native_times(spec, trials, identity):
    name = spec["case_id"]
    trials = sorted(trials, key=lambda r: r["rep"])
    check([r["rep"] for r in trials] == list(range(1, 8)), name)
    times = []
    for row in trials:
        check(row["mode"] == "ordinary" and row["http_status"] == 200 and row["valid"] is True
              and row["boot_id"] == identity["host"]["boot_id"]
              and row["worker_nonce"] == identity["worker"]["worker_nonce"]
              and all(row[k] == spec[k] for k in ("request_sha256", "input_sha256", "artifact_digests"))
              and row["expected_stdout_sha256"] == spec["expected_sha256"], name)
        sse = verified(row["response_body"].encode(), row["sse_sha256"])
        result, = [json.loads(part.split(b"\n", 1)[0])
                   for part in sse.split(b"event: result\ndata: ")[1:]]
        cpu = row["accounting"]
        check(result["status"] == row["status"] == "Accepted" and result["verdict_source"] == "stdout"
              and result["exit_code"] == 0 and result["cpu_accounting"] == cpu
              and cpu["selected_source"] == "wait_rusage"
              and type(row["raw_cpu_ns"]) is int and row["raw_cpu_ns"] > 0
              and result["cpu_time_ns"] == row["raw_cpu_ns"] == cpu["wait_target_ns"]
              == cpu["wait_user_ns"] + cpu["wait_system_ns"] - cpu["rusage_baseline_ns"], name)
        times.append(row["raw_cpu_ns"])
    return times


def panel_rows(root, panel):
    folder = Path(root) / "reference/ordinary-reference"
    raw = [(folder / filename).read_bytes() for filename in FILES]
    expected, n = PANELS[panel]
    verified(b"".join(bytes.fromhex(digest(data)) for data in raw), expected)
    manifest, identity, platform = map(json.loads, raw[:3])
    check(digest(raw[0]) == identity["manifest_sha256"] and identity["ordinary"] is True
          and platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
          and identity["host"]["affinity"] == identity["worker"]["affinity"] == [1]
          and identity["host"]["cpu1_thread_siblings"] == "1", panel)
    cases = [r for r in manifest["cases"] if r["language"] in ("CPP20", "RUST2024")]
    check(len(cases) == n and len({r["case_id"] for r in cases}) == n, panel)
    trials = defaultdict(list)
    for trial in map(json.loads, gzip.decompress(raw[3]).splitlines()):
        trials[trial["case_id"]].append(trial)
    for spec in cases:
        name = spec["case_id"]
        check(Path(name).name == name, "invalid packet name")
        packet = (folder / (name + ".json.gz")).read_bytes()
        body = json.loads(verified(gzip.decompress(packet), spec["request_sha256"]))
        main, = body["binaries"]
        check(main["name"] == body["entry_point"] == spec["entry_point"] == "Main"
              and body["lang"] == spec["language"] and set(spec["artifact_digests"]) == {"Main"}, name)
        binary = verified(base64.b64decode(main["data_b64"], validate=True), spec["artifact_digests"]["Main"])
        stdin = verified(body["stdin"].encode(), spec["input_sha256"])
        verified(body["expected_stdout"].encode(), spec["expected_sha256"])
        yield dict(panel=panel, case=name, problem=spec["problem"], language=spec["language"],
                   request_sha256=spec["request_sha256"], registration_sha256=identity["manifest_sha256"],
                   binary_sha256=spec["artifact_digests"]["Main"], input_sha256=spec["input_sha256"],
                   source_sha256=spec["source_sha256"], expected_sha256=spec["expected_sha256"],
                   reference="aonohako_wait_rusage",
                   gce_samples_ns=native_times(spec, trials[name], identity)), binary, stdin


def iter_cases(counter, observer, paired, existing, prior):
    used = prior_exclusions(existing, prior)
    seen = {key: set() for key in used}
    languages = Counter()
    for panel, root in (("counter", counter), ("observer", observer), ("paired", paired)):
        for meta, binary, stdin in panel_rows(root, panel):
            check(all(meta[k] not in values for k, values in used.items()), "overlap in " + panel)
            check(meta["input_sha256"] not in seen["input_sha256"], "duplicate input")
            for k in seen:
                seen[k].add(meta[k])
            languages[meta["language"]] += 1
            yield meta, binary, stdin
    check(languages == {"CPP20": 32, "RUST2024": 32}
          and all(len(seen[k]) == 16 for k in ("problem", "source_sha256", "binary_sha256")),
          "incomplete cohort")
