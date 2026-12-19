"""Synthetic native GCE responses and both corpus journal encodings."""
import gzip
import json
import lzma
from unittest import TestCase, mock

from experiments.locality import corpus_receipts as study


def response(ns=2_010_003):
    reg = dict(accepted_limit_ms=6000, raw_watchdog_ms=12000, wall_time_ms=30000, stdout_capture_bytes=1024)
    spec = dict(case_id="a", language="CPP20", artifact_digests={"Main": "binary"},
                expected_sha256=study.digest(b"ok\n"), request_sha256="request", input_sha256="stdin")
    expected = dict(ordinal=42, rep=1, boot_id="boot", worker_nonce="worker")
    fields = dict(selected_source="wait_rusage", wait_user_ns=ns + 2, wait_system_ns=7, rusage_baseline_ns=9)
    cpu = dict(fields, wait_target_ns=ns, process_clock_peak_ns=ns - 1, process_clock_baseline_ns=50)
    result = dict(status="Accepted", exit_code=0, verdict_source="stdout", cpu_time_ns=ns,
                  cpu_time_ms=-(-ns // 1_000_000), cpu_accounting=cpu, memory_kb=2048,
                  time_ms=13000, wall_time_ms=13000, process_cpu_time_ms=3)
    trial = dict(expected, **fields, case="a", language="CPP20", mode="ordinary", status="Accepted",
                 exit_code=0, valid=True, verdict_source="stdout", artifacts=spec["artifact_digests"],
                 expected_sha256=spec["expected_sha256"], request_sha256="request", input_sha256="stdin",
                 stdout_sha256=spec["expected_sha256"], stdout_bytes=3, stdout_truncated=None,
                 stderr_sha256=study.digest(b""), stderr_bytes=0, stderr_truncated=None,
                 cpu_ns=ns, accounting=cpu, wall_time_ms=13000)
    return trial, result, spec, expected, reg


def replay(trial, result, spec, expected, reg, *, text="ok", suffix="", ordinal=42):
    def event(kind, **fields):
        return f"event: {kind}\ndata: {json.dumps(fields)}\n\n"

    raw = (event("progress", stage="accepted", request_id=5) + event("progress", stage="start", request_id=5)
           + event("log", stream="stdout", chunk=text) + event("log", stream="stdout", chunk="\n")
           + event("result", **result) + suffix)
    # Even forged events get a matching digest. Exercise semantic checks.
    trial = dict(trial, sse_bytes=len(raw.encode()), sse_sha256=study.digest(raw.encode()))
    return study.receipt(trial, dict(ordinal=ordinal, response_body=raw), spec, expected, reg)


class CorpusReceipts(TestCase):
    def test_wait_cpu_and_distinct_limits(self):
        self.assertEqual(replay(*response()), 2_010_003)
        self.assertEqual(replay(*response(6_000_000_000)), 6_000_000_000)
        # A wall duration above either CPU limit is allowed. CPU usage
        # above the acceptance limit still fails below the raw watchdog.
        with self.assertRaises(ValueError):
            replay(*response(6_000_000_001))
        trial, result, spec, expected, reg = response()
        with self.assertRaises(ValueError):
            replay(trial, result, spec, expected, dict(reg, raw_watchdog_ms=2))

    def test_reject_mismatched_worker_case_trial_or_frame(self):
        trial, result, spec, expected, reg = response()
        for key, bad in dict(ordinal=41, rep=True, case="b", language="RUST2024", worker_nonce="wrong",
                             boot_id="other", artifacts={"Main": "wrong"}, request_sha256="wrong",
                             input_sha256="wrong", stdout_bytes=4, stdout_truncated=True, stderr_bytes=1,
                             cpu_ns=2_010_004, mode="metered", valid=False, status="Wrong Answer").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                replay(dict(trial, **{key: bad}), result, spec, expected, reg)
        for changes in (dict(text="no"), dict(ordinal=43), dict(suffix="event: result\ndata: {}\n\n")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replay(*response(), **changes)

    def test_reject_contradictory_terminal_and_matching_bad_accounting(self):
        trial, result, spec, expected, reg = response()
        for key, bad in dict(status="Time Limit Exceeded", exit_code=1, cpu_time_ms=2, cpu_time_ns=2_010_000,
                             verdict_source="cpu_time", work_measurement={}, cpu_time_normalization={},
                             cpu_time_sampling={}, stdout_truncated=True).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                replay(trial, dict(result, **{key: bad}), spec, expected, reg)
        for key, bad in dict(selected_source="process_clock", process_clock_peak_ns=2_010_003,
                             rusage_baseline_ns=0, wait_target_ns=2_010_004, wait_system_ns=True).items():
            changed = dict(trial["accounting"], **{key: bad})
            forged = dict(trial, accounting=changed)
            if key in trial:
                forged[key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                replay(forged, dict(result, cpu_accounting=changed), spec, expected, reg)

    def test_bound_encodings_and_expanded_bytes(self):
        raw = b'{"ordinal":1}\n'
        original = gzip.compress(raw, mtime=0)
        sha = study.digest(original)
        hashes = {"raw-sse.jsonl.gz": sha, "trials.jsonl": study.digest(raw)}
        for name in ("trials.jsonl", "raw-sse.jsonl"):
            files = {f"gce/{name}.gz": original, f"gce/{name}.xz": lzma.compress(raw)}
            enc = {f"gce/{name}.xz": dict(input_gzip_sha256=sha, uncompressed_sha256=study.digest(raw))}
            for fmt in (None, enc):
                self.assertEqual(list(study.journal(files.__getitem__, hashes, fmt, name)), [dict(ordinal=1)])
                with self.assertRaises(ValueError):
                    list(study.journal(files.__getitem__, dict.fromkeys(hashes, "wrong"), fmt, name))
            enc[f"gce/{name}.xz"]["uncompressed_sha256"] = "wrong"
            with self.assertRaises(ValueError):
                list(study.journal(files.__getitem__, hashes, enc, name))

    def test_evidence_bound_to_aonohako_commit_and_panel(self):
        for panel in study.INDEX:
            with mock.patch.object(study, "git", return_value=b"{}") as read:
                with self.assertRaises(ValueError):
                    study.samples(None, panel, dict(study=panel), [])
                read.assert_called_once_with(None, f"docs/durante/{panel}/evidence/sha256.json",
                                             "ae1322612ad40fa664bdf4edc35f8c041a68d5e7")
