"""Check the six recorded programs and synthetic boundary cases."""
import gzip
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import default_model as model, rome
from experiments.locality.benchmark import sha
from experiments.locality.test_working_set import synthetic_run


class Rome(TestCase):
    def test_replay_milan_prices_on_rome(self):
        data = rome.revision.read(rome.ARCHIVE)
        self.assertEqual(model.fingerprint(data),
                         "cb1d631db11aa2d49b5a5c46640b6dfb8fbc7929ecedba40a1198a92c13f8ec3")
        result = rome.score(data)
        self.assertTrue(all(len(r["gce_samples_ns"]) == 18 for r in data["rows"]))
        for name in ("all", "split_gce"):
            self.assertEqual(result[name]["n"], 6)
            self.assertEqual(result[name]["within_30pct"], 4)
        self.assertEqual(result["work_changes"], {})
        self.assertEqual(result["deadlines"], dict(n=12, native_timeouts=6, false_pass=1, false_timeout=1))

    def setUp(self):
        self.workload = dict(id="case", source="cpp\r\n",
                             cases=[dict(scale=1, input="42\n", expected_stdout="7\n")])
        self.spec = dict(case="case", problem="case", panel="rome", language="CPP20", request_sha256=None,
                         source_sha256=sha(b"cpp\r\n"), binary_sha256=sha(b"elf"), input_sha256=sha(b"42\n"),
                         expected_sha256=sha(b"7\n"), gce_samples_ns=list(range(1, 19)),
                         limits=[dict(boundary="low", limit_ms=2, native_timeout=True),
                                 dict(boundary="high", limit_ms=3, native_timeout=False)])
        self.account = dict(selected_source="wait_rusage", wait_target_ns=2_000_001, process_clock_peak_ns=1,
                            wait_user_ns=2_000_000, wait_system_ns=101, rusage_baseline_ns=100)
        self.result = dict(cpu_accounting=self.account, cpu_time_ns=2_000_001, cpu_time_ms=3,
                           status="Accepted", verdict_source="stdout", exit_code=0)

    def test_original_document_and_all_payload_digests(self):
        with patch.object(Path, "read_bytes", return_value=b"{}"), self.assertRaises(ValueError):
            rome.registered(SimpleNamespace(aonohako=Path()))
        self.assertEqual(rome.payload(self.spec, self.workload, b"elf"), (self.spec, b"elf", b"42\n"))
        case, = self.workload["cases"]
        for change in (dict(source="cpp\n"), dict(cases=[dict(case, input="43\n")]),
                       dict(cases=[dict(case, expected_stdout="7")])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rome.payload(self.spec, self.workload | change, b"elf")
        with self.assertRaises(ValueError):
            rome.payload(self.spec, self.workload, b"other ELF")
        with self.assertRaises(ValueError):
            rome.payload(dict(self.spec, binary_sha256="0" * 64), self.workload, b"elf")

    def test_instrumented_incomplete_or_inconsistent_readings(self):
        self.assertEqual(rome.native_time(self.result), 2_000_001)
        for change in (dict(cpu_time_ms=2), dict(raw_cpu_time_ns=1), dict(work_measurement={}),
                       dict(exit_code=1), dict(verdict_source="wall_time"), dict(status="Time Limit Exceeded"),
                       dict(cpu_accounting=dict(self.account, selected_source="process_clock")),
                       dict(cpu_accounting=dict(self.account, rusage_baseline_ns=99))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rome.native_time(self.result | change)

    def test_boundary_responses_are_authenticated_and_not_completions(self):
        result = dict(self.result, status="Time Limit Exceeded", verdict_source="cpu_time")
        del result["exit_code"]
        accepted = dict(self.result, cpu_time_ns=3_000_000,
                        cpu_accounting=dict(self.account, wait_target_ns=3_000_000, wait_user_ns=2_999_999))

        def check(low, high, *, corrupt=False):
            pairs, replies = [], []
            for limit, reads in zip(self.spec["limits"], (low, high), strict=True):
                raw = [json.dumps(r).encode() for r in reads]
                replies.extend(raw)
                pairs.append(dict(workload_id="case", boundary=limit["boundary"], nominal_ms=limit["limit_ms"],
                                  observed_native_statuses=[r["status"] for r in reads],
                                  response_sha256=list(map(sha, raw)), cpu_time_ns=[r["cpu_time_ns"] for r in reads],
                                  verdict_sources=[r["verdict_source"] for r in reads]))
            report = dict(external_workloads={"case": {}}, online_observed_native_boundaries=dict(pairs=pairs))
            if corrupt:
                replies[-1] += b" "
            with patch.object(Path, "read_bytes", side_effect=replies):
                return rome.verify_boundaries(Path(), report)

        low, high = [result] * 3, [accepted] * 3
        self.assertEqual(check(low, high), {"case": self.spec["limits"]})
        with self.assertRaises(ValueError):
            check(low, high, corrupt=True)
        at_limit = dict(result, cpu_time_ns=2_000_000, cpu_time_ms=2,
                        cpu_accounting=dict(self.account, wait_target_ns=2_000_000, wait_user_ns=1_999_999))
        for invalid in (low[:2], [at_limit] * 3, [self.result] * 3,
                        [dict(result, verdict_source="wall_time")] * 3,
                        [*low[:2], dict(at_limit, status="Accepted", verdict_source="stdout", exit_code=0)]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check(invalid, high)
        with self.assertRaises(ValueError):
            rome.native_time(result)

    def test_offline_capture_keeps_both_denominators_and_authenticates_order(self):
        counts = dict(instructions=100, cpu_ns=10, wall_ns=20, movs_bytes=0, stos_bytes=0)
        row = dict(self.spec, **synthetic_run(self.spec), first="v15", v14=counts)
        with patch.object(rome, "REFERENCE", model.fingerprint([self.spec])):
            meta = dict(rome.contract(), cpu=1, model="host", kernel="kernel", timeout=90)
            data = dict(meta=meta, rows=[row], rows_sha256=model.fingerprint([row]))
            packed = gzip.compress(json.dumps(data).encode(), mtime=0)
            with patch.object(Path, "read_bytes", return_value=packed):
                replay = rome.revision.read(rome.ARCHIVE)
            for ns, false_pass, false_timeout in ((2_000_000, 1, 0), (3_000_000, 0, 0), (3_000_001, 0, 1)):
                with patch.object(rome.validation, "times", return_value={"ordinary": [ns]}) as estimate, \
                        patch.object(rome.peer, "compare", side_effect=lambda rows, _: rows[0]["gce_samples_ns"]):
                    result = rome.score(replay)
                estimate.assert_called_once()
                self.assertEqual(result["all"], list(range(1, 19)))
                self.assertEqual(result["split_gce"], list(range(13, 19)))
                self.assertEqual(result["deadlines"], dict(n=2, native_timeouts=1, false_pass=false_pass,
                                                           false_timeout=false_timeout))
            low, high = self.spec["limits"]
            for change in (dict(input_sha256="changed"), dict(binary_sha256="changed"), dict(first="v14"),
                           dict(limits=[dict(low, limit_ms=1), high]),
                           dict(limits=[low, dict(high, native_timeout=True)]),
                           dict(gce_samples_ns=list(range(18, 0, -1))), dict(rep_locality={}), dict(v14={})):
                rows = [row | change]
                with self.subTest(change=change), self.assertRaises(ValueError):
                    rome.validate(dict(data, rows=rows, rows_sha256=model.fingerprint(rows)))
            with self.assertRaises(ValueError):
                rome.validate(dict(data, meta=dict(meta, client="changed")))
            with self.assertRaises(ValueError):
                rome.validate(dict(data, rows_sha256="changed"))
