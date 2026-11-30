"""Check the calibrated estimator through its operator entry point."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from experiments.frontier_fill_clock.estimate_input import install_registered_files
from experiments.frontier_fill_clock.score import FRONTIER_ELF, RESULTS

HERE = Path(__file__).resolve().parent
REGISTERED = os.environ.get("DURANTE_FRONTIER_REGISTERED_FILES")


def cli(folder, input_bytes, *options):
    return subprocess.run([sys.executable, "-B", HERE / "estimate_input.py", "--registered-files", folder, "--stdin", "-", *options],
                          input=input_bytes, capture_output=True, timeout=25)


class EstimateInput(unittest.TestCase):
    def test_changed_program_is_rejected_before_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "bin").mkdir()
            (folder / "bin/frontier").write_bytes(b"wrong program")
            with self.assertRaisesRegex(ValueError, "does not match: bin/frontier"):
                install_registered_files(folder, folder / "private")

    @unittest.skipUnless(REGISTERED, "requires the six registered runtime files")
    def test_bounds_option_matches_all_frozen_locality_inputs(self):
        from experiments.frontier_locality_clock import corpus
        expected = json.loads((HERE.parent / "frontier_locality_clock/predictions.json").read_bytes())
        for case in corpus.cases():
            with self.subTest(case=case["case"]):
                frozen = expected[case["case"]]
                run = cli(REGISTERED, case["stdin"].encode(), "--bounds-comparison")
                self.assertEqual(run.returncode, 0, run.stderr)
                result = json.loads(run.stdout)
                self.assertEqual(result["stdin_sha256"], frozen["input_sha256"])
                self.assertEqual((result["eligible_visits"], result["bounds_rejections"]),
                                 (frozen["reads"], frozen["queue_visits"] - frozen["reads"]))
                self.assertEqual(result["forecast_ns"], frozen["forecast_ns"]["fill_interpolation"])
                self.assertEqual(result["comparison_forecasts_ns"],
                                 {"bounds_rejections": frozen["forecast_ns"]["bounds_rejections"]})

    @unittest.skipUnless(REGISTERED, "requires the six registered runtime files")
    def test_cli_prices_unregistered_input_and_reports_hashes(self):
        data = b"350001 6\n350001 1 7 31 127 511\n"
        run = cli(REGISTERED, data)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual((result["state"], result["authority"], result["queue_visits"]), ("priced", "diagnostic_only", 6))
        self.assertEqual(result["stdin_sha256"], sha256(data).hexdigest())
        self.assertEqual(result["stdout_sha256"], sha256(b"1\n").hexdigest())
        self.assertEqual(result["executable_sha256"], FRONTIER_ELF)
        self.assertEqual(result["calibration_results_sha256"], RESULTS)
        self.assertEqual(result["fill_support"], [18, 148497])
        self.assertGreater(result["forecast_ns"], 0)

    @unittest.skipUnless(REGISTERED, "requires the six registered runtime files")
    def test_cli_outside_and_failed_solver(self):
        outside = cli(REGISTERED, b"12000000 6\n12000000 1 7 31 127 511\n")
        self.assertEqual(outside.returncode, 0, outside.stderr)
        result = json.loads(outside.stdout)
        self.assertGreater(result["fill_visits"], result["fill_support"][1])
        self.assertEqual(result["state"], "outside_fill_range")
        self.assertIsNone(result["forecast_ns"])
        failed = cli(REGISTERED, b"-1 1\n1\n")
        self.assertEqual((failed.returncode, failed.stdout), (2, b""))

    @unittest.skipUnless(REGISTERED, "requires the six registered runtime files")
    def test_all_held_out_forecasts_match_measured_visits(self):
        from experiments.frontier_fill_clock.corpus import cases
        expected = {r["case"]: r for r in json.loads((HERE / "results.json").read_bytes())["primary"]["cells"]}
        for case in cases():
            with self.subTest(case=case["case"]):
                run = cli(REGISTERED, case["stdin"].encode())
                self.assertEqual(run.returncode, 0, run.stderr)
                result = json.loads(run.stdout)
                cell = expected[case["case"]]
                self.assertEqual(result["stdin_sha256"], cell["input_sha256"])
                self.assertEqual(result["stdout_sha256"], case["stdout_sha256"])
                self.assertEqual((result["queue_visits"], result["fill_visits"]), (cell["queue_visits"], cell["fill_visits"]))
                self.assertEqual(result["forecast_ns"], cell["forecast_ns"]["fill_interpolation"])
