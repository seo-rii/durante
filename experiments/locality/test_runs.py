"""Replay full CLI and HTTP results, including work-budget receipts."""
import gzip
import json
import subprocess
import sys
import unittest

from experiments.locality import default_model as model

DIGEST = "0572f87269bccb163a801bda147f9f3588664573a447e74de8bcf2f0d0038a3f"


class CompletedRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model.read_model()
        raw = gzip.decompress((model.HERE / "runs.json.gz").read_bytes())
        cls.data = json.loads(raw, object_pairs_hook=model.unique)
        if model.fingerprint(cls.data) != DIGEST:
            raise ValueError("changed command or worker responses")

    def test_received_responses_match_worker_and_embedded_work(self):
        raw = gzip.decompress((model.HERE / "forwarded.json.gz").read_bytes())
        pairs = json.loads(raw, object_pairs_hook=model.unique)["pairs"]
        received = self.data["aonohako"]
        self.assertEqual(len(received), 67)
        self.assertEqual([r["kind"] for r in received], ["ordinary", "exact", "cutoff"] + 64 * ["extra"])
        for row, pair in zip(received, pairs, strict=True):
            for key in ("work_measurement", "work_measurement_execution"):
                self.assertEqual(key in row, key in pair)
                if key in row:
                    self.assertEqual(model.fingerprint(row[key]), pair[key]["worker_sha256"])
            if row["kind"] == "cutoff":
                self.assertEqual(row["work_measurement_execution"]["state"], "budget_exceeded")
                # Even adding a fake successful exit cannot turn an observed
                # prefix into a complete measurement.
                for invalid in (row, row | {"exit_code": 0}, row["work_measurement"]):
                    with self.assertRaises(ValueError):
                        model.predict(invalid, self.model)
                continue
            result = model.predict(row, self.model)
            self.assertTrue(result["installation_matched"])
            self.assertEqual(result, model.predict(row["work_measurement"], self.model))
            if row["clock"]:
                execution = row["work_measurement_execution"]
                clock = execution["clock"]
                altered = dict(clock["progress"], instructions=clock["progress"]["instructions"] + 1)
                changed = dict(execution, clock=dict(clock, progress=altered))
                with self.assertRaisesRegex(ValueError, "raw work clock"):
                    model.predict(dict(row, work_measurement_execution=changed), self.model)

    def test_durante_run_with_and_without_clock(self):
        runs = self.data["durante"]
        self.assertEqual(set(runs), {"cpp-plain", "cpp-clock", "rust-plain", "rust-clock"})
        for name, row in runs.items():
            self.assertEqual("work_budget" in row, name.endswith("-clock"))
            result = model.predict(row, self.model)
            self.assertFalse(result["installation_matched"])
            self.assertEqual(result, model.predict(row["measurement"], self.model))
            if "work_budget" in row:
                incorrect = dict(row["work_budget"], movs_bytes=row["work_budget"]["movs_bytes"] + 1)
                with self.assertRaisesRegex(ValueError, "work budget"):
                    model.predict(dict(row, work_budget=incorrect), self.model)

    def test_packaged_revision_has_one_price_across_all_four_paths(self):
        raw = gzip.decompress((model.HERE / "bridge.json.gz").read_bytes())
        reports = model.decode_report(raw)
        self.assertEqual(model.fingerprint(reports),
                         "9c123ca19f80c6425c7a8a63a3be38ecb856f8c36ffeb88774acd994f5dd5d0c")
        self.assertEqual(set(reports), {f"{tool}-{mode}" for tool in ("aonohako", "durante")
                                        for mode in ("clock", "plain")})
        self.assertEqual(reports["durante-clock"]["work_budget"]["limit"], 851979)
        self.assertNotIn("work_budget", reports["durante-plain"])
        expected = reports["aonohako-clock"]
        self.assertEqual(expected["installation"]["source_commit"], model.NEW_SOURCE)
        self.assertEqual(expected["installation"]["client_sha256"], model.NEW_CLIENT)
        for name, report in reports.items():
            work = model.unwrap(report)
            for key in ("instructions", "rep_breakdown", "locality", "activity", "rep_locality"):
                self.assertEqual(work[key], expected[key], (name, key))
            result = model.predict(report, self.model, limit_ms=2)
            self.assertEqual(result["installation_matched"], name.startswith("aonohako-"))
            self.assertEqual(result["estimated_cpu_ns"], 1_573_159)
            self.assertFalse(result["simulated_over_limit"])
            self.assertFalse(result["trusted_verdict_eligible"])

    def test_stdin_with_only_the_standard_library(self):
        command = [sys.executable, "-S", "-B", model.__file__, "--report", "-", "--limit-ms", "10"]
        for row in (self.data["aonohako"][1], self.data["durante"]["rust-plain"]):
            raw = json.dumps(row).encode()
            output = subprocess.check_output(command, input=raw, timeout=60)
            expected = model.predict(row, self.model, limit_ms=10)
            if "work_measurement_execution" in row:
                self.assertTrue(row["work_measurement_execution"]["output_matches"])
                for price in (expected, expected["worker_projection"]):
                    price["simulated_verdict"] = "Time Limit Exceeded" if price["simulated_over_limit"] else "Accepted"
            self.assertEqual(json.loads(output), expected)
        duplicate = b'{"schema":1,' + raw[1:]
        bad = subprocess.run(command, input=duplicate, capture_output=True, timeout=60)
        self.assertEqual(bad.returncode, 2)
        self.assertIn(b"duplicate JSON key", bad.stderr)
        self.assertFalse(bad.stdout)

    def test_deadlines_on_individual_rows_and_an_explicit_override(self):
        command = [sys.executable, "-S", "-B", model.__file__, "--report", "-", "--jsonl"]
        original = self.data["aonohako"][0]
        direct = dict(original, verdict_source="stdout")
        price = model.predict(direct, self.model)
        limit = price["estimated_cpu_ms_ceil"]
        self.assertGreater(limit, 1)
        lines = [dict(direct, limit_ms=limit), dict(direct, limit_ms=limit, status="Wrong Answer"),
                 dict(direct, limit_ms=limit - 1), dict(original, limit_ms=limit),
                 dict(direct["work_measurement"], limit_ms=limit - 1), direct]
        raw = b"".join(json.dumps(r).encode() + b"\n" for r in lines)
        for extra in ([], ["--limit-ms", str(limit)]):
            output = subprocess.check_output(command + extra, input=raw, timeout=60)
            results = list(map(json.loads, output.splitlines()))
            self.assertEqual([r.get("simulated_verdict") for r in results],
                             ["Accepted", "Wrong Answer", "Accepted" if extra else "Time Limit Exceeded",
                              None, None, "Accepted" if extra else None])
            for row, result in zip(lines, results, strict=True):
                result.pop("simulated_verdict", None)
                projection = result["worker_projection"]
                verdict = projection.pop("simulated_verdict", None)
                if row.get("verdict_source") == "stdout" and "limit_ms" in result:
                    self.assertEqual(verdict, "Time Limit Exceeded" if projection["simulated_over_limit"]
                                     else row["status"])
                else:
                    self.assertIsNone(verdict)
                self.assertEqual(result, model.predict(row, self.model,
                                                       limit_ms=limit if extra else row.get("limit_ms")))
        for bad in ({"limit_ms": x} for x in [0, -1, True, None, "2", 1.5]):
            bad_row = json.dumps(direct | bad).encode()
            failed = subprocess.run(command, input=raw + bad_row, capture_output=True, timeout=60)
            self.assertEqual(failed.returncode, 2)
            self.assertIn(b"line 7", failed.stderr)
            self.assertEqual(len(failed.stdout.splitlines()), 6)

    def test_stream_uses_the_same_model_and_stops_at_the_first_interruption(self):
        command = [sys.executable, "-S", "-B", model.__file__, "--report", "-", "--jsonl"]
        workers = self.data["aonohako"]
        rows = [r for r in workers if r["kind"] != "cutoff"] + list(self.data["durante"].values())
        raw = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        output = subprocess.check_output(command, input=raw, timeout=60)
        self.assertEqual(list(map(json.loads, output.splitlines())),
                         [model.predict(row, self.model) for row in rows])
        raw = b"".join(json.dumps(r).encode() + b"\n" for r in workers[:4])
        failed = subprocess.run(command, input=raw, capture_output=True, timeout=60)
        self.assertEqual(failed.returncode, 2)
        self.assertIn(b"line 3", failed.stderr)
        self.assertEqual(len(failed.stdout.splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
