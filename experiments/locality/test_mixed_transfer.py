"""Exercise the native receipts and offline replay without running a guest."""
import base64
import gzip
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import default_model as m, mixed_transfer as study
from experiments.locality.benchmark import sha
from experiments.locality.test_working_set import synthetic_run


class MixedTransfer(TestCase):
    def test_registered_inputs_are_scored_once_per_binary_and_input(self):
        data = study.revision.read(study.ARCHIVE)
        self.assertEqual(m.fingerprint(data),
                         "53fce834a123d12d097cca3f6224b71a75d075bd001caf32bc2f23528b2c5483")
        result = study.score(data)
        self.assertEqual(result["known_solvers"], 18)
        self.assertEqual(result["all"]["n"], 32)
        self.assertEqual(result["all"]["within_30pct"], 30)
        self.assertEqual(result["all"]["within_20pct"], 16)
        self.assertEqual(result["at_least_100ms"]["n"], 4)
        self.assertEqual(result["at_least_100ms"]["within_30pct"], 4)
        self.assertEqual(result["scaling"], dict(groups=18, pairs=14, median_ratio_error_pct=21.43,
                                                  ratio_within_30pct=8, stable_order=13, correct_order=12))
        self.assertTrue(all(len(r["gce_samples_ns"]) == 7 for r in data["rows"]))
        self.assertTrue(all(set(diff) == {"instructions"} for diff in result["work_changes"].values()))

    def setUp(self):
        self.stdout = "7\n"
        self.body = dict(lang="CPP20", problem_id="component-followup-test", entry_point="Main",
                         stdin="3 4\n", expected_stdout=self.stdout, limits=dict(time_ms=20_000),
                         binaries=[dict(name="Main", data_b64=base64.b64encode(b"elf").decode())])
        wire = json.dumps(self.body).encode()
        self.packet = gzip.compress(wire, mtime=0)
        self.spec = dict(case_id="test", request_sha256=sha(wire), expected_sha256=sha(self.stdout.encode()),
                         input_sha256=sha(self.body["stdin"].encode()), artifact_digests={"Main": sha(b"elf")})
        self.row = dict(panel="scalar-coins", case="test", variant=1, problem="coins", language="CPP20",
                        source_sha256=sha(b"source"), binary_sha256=sha(b"elf"), input_sha256=self.spec["input_sha256"],
                        request_sha256=sha(wire), expected_sha256=self.spec["expected_sha256"],
                        packet_sha256=sha(self.packet), gce_samples_ns=[2_000_001] * 7)
        self.account = dict(process_clock_baseline_ns=0, process_clock_peak_ns=1_500_000,
                            wait_target_ns=2_000_001, selected_source="wait_rusage",
                            wait_user_ns=2_000_000, wait_system_ns=200_000, rusage_baseline_ns=199_999)

    def trial(self, *, stdout=None, cpu=None, **changes):
        result = dict(status="Accepted", verdict_source="stdout", exit_code=0, cpu_accounting=cpu or self.account,
                      cpu_time_ns=2_000_001, cpu_time_ms=3) | changes
        log = dict(stream="stdout", chunk=self.stdout if stdout is None else stdout)
        frames = [("progress", {}), ("progress", {}), ("log", log), ("result", result)]
        response = "".join(f"event: {event}\ndata: {json.dumps(data)}\n\n" for event, data in frames)
        return dict(self.spec, mode="ordinary", http_status=200, valid=True, status="Accepted",
                    expected_stdout_sha256=self.spec["expected_sha256"], raw_cpu_ns=result["cpu_time_ns"],
                    accounting=result["cpu_accounting"], response_body=response, sse_sha256=sha(response.encode()))

    def test_only_completed_ordinary_wait_rusage_with_exact_stdout(self):
        self.assertEqual(study.receipt(self.trial(), self.spec), 2_000_001)
        for changes in (dict(stdout="7"), dict(stdout_truncated=True), dict(exit_code=1),
                        dict(status="Time Limit Exceeded"), dict(verdict_source="cpu_time"),
                        dict(work_measurement={}), dict(cpu_time_sampling={}), dict(cpu_time_ms=2),
                        dict(cpu_time_ns=2_000_002), dict(cpu=dict(self.account, wait_user_ns=0)),
                        dict(cpu=dict(self.account, process_clock_peak_ns=2_000_001)),
                        dict(cpu=dict(self.account, selected_source="process_clock"))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                study.receipt(self.trial(**changes), self.spec)
        for field in ("input_sha256", "request_sha256", "artifact_digests", "expected_stdout_sha256",
                      "sse_sha256", "mode", "valid", "raw_cpu_ns", "accounting"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.receipt(self.trial() | {field: None}, self.spec)

    def test_packet_requires_all_nested_digests(self):
        with patch.object(Path, "read_bytes", return_value=self.packet):
            self.assertEqual(list(study.inputs(Path(), [self.row])), [(self.row, b"elf", b"3 4\n")])
            for key in ("packet_sha256", "request_sha256", "binary_sha256", "input_sha256", "expected_sha256"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    list(study.inputs(Path(), [self.row | {key: "0" * 64}]))

    def test_reuse_only_the_solver_across_panels(self):
        prior = study.prior_rows()
        self.assertEqual(len(prior), 984 + 105 + 64 + 24 + 42 + 78 + 52)
        old = next(r for r in prior if r["panel"] == "native-sensitivity")
        row = self.row | {k: old[k] for k in study.size_transfer.SOLVER}
        study.check_transfer([row], prior)
        for key in ("binary_sha256", "source_sha256", "problem", "language"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "unknown solver"):
                study.check_transfer([row | {key: "changed"}], prior)
        for panel in ("native-sensitivity", "long-native", "confirmation100-blind", "parallel"):
            old = next(r for r in prior if r["panel"] == panel)
            with self.subTest(panel=panel), self.assertRaisesRegex(ValueError, "reused input"):
                study.check_transfer([dict(row, input_sha256=old["input_sha256"])], prior)
        with self.assertRaisesRegex(ValueError, "reused input"):
            study.check_transfer([row, dict(row, case="renamed", request_sha256="other")], prior)
        request = next(r["limits"][0]["request_sha256"] for r in prior if r.get("limits"))
        with self.assertRaisesRegex(ValueError, "reused request"):
            study.check_transfer([dict(row, request_sha256=request)], prior)

    def test_offline_capture_binds_native_labels_and_client(self):
        prior = dict(self.row, case="earlier", request_sha256="old", input_sha256="previous")
        counts = dict(instructions=100, cpu_ns=10, wall_ns=20, movs_bytes=0, stos_bytes=0)
        pair = dict(self.row, **synthetic_run(self.row), first="v15", v14=counts)
        with patch.object(study, "REFERENCE", m.fingerprint([self.row])), \
                patch.object(study, "PANELS", {"scalar-coins": 1}), \
                patch.object(study, "prior_rows", return_value=[prior]):
            meta = dict(study.contract(), cpu=1, kernel="k", model="m", timeout=90)
            data = dict(meta=meta, rows=[pair], rows_sha256=m.fingerprint([pair]))
            packed = gzip.compress(json.dumps(data).encode(), mtime=0)
            with patch.object(Path, "read_bytes", return_value=packed):
                unpacked = study.revision.read(study.ARCHIVE)
            self.assertEqual(study.validate(unpacked), [pair])
            stale = dict.fromkeys(m.native.ACTIVITY, 0) | {"version": 1}
            for change in (dict(gce_samples_ns=[100] * 7), dict(first="v14"), dict(rep_locality={}),
                           dict(activity=stale),
                           dict(v14={}), dict(packet_sha256="wrong")):
                rows = [pair | change]
                with self.subTest(change=change), self.assertRaises(ValueError):
                    study.validate(dict(data, rows=rows, rows_sha256=m.fingerprint(rows)))
            with self.assertRaises(ValueError):
                study.validate(dict(data, meta=dict(meta, client="other")))
            with self.assertRaises(ValueError):
                study.validate(dict(data, rows_sha256="changed"))
            for rows in ([], [pair, pair]):
                with self.assertRaises(ValueError):
                    study.validate(dict(data, rows=rows, rows_sha256=m.fingerprint(rows)))
