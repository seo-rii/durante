import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.residue_fallback_clock import model as fitted
from experiments.residue_fallback_clock.score import CAPTURE_SHA, PANEL_SHA, passes, score


class ResiduePrice(unittest.TestCase):
    def test_independent_price_reproduction_from_first_boot(self):
        stored = fitted.TRAINING / "evidence/primary/guest.tar.gz"
        archive = os.environ.get("DURANTE_RESIDUE_TRAINING_RAW")
        if archive:
            stored = Path(archive)
        if not stored.is_file():
            self.skipTest("requires the previous study's registered primary archive")
        self.assertEqual(fitted.derive_slope(stored), fitted.SLOPE)
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / "raw.tar.gz"
            changed.write_bytes(b"other boot")
            with self.assertRaisesRegex(ValueError, "changed frozen source"):
                fitted.derive_slope(changed)

    def test_zero_fallback_and_changed_executable(self):
        model = fitted.load_model()
        for hot in (0, 5489):
            sites = {"17887": hot}
            row = fitted.predict(model, sites)
            self.assertEqual(row["fallback_visits"], 0)
            self.assertEqual(row["forecast_ns"], row["heap_forecast_ns"])
            self.assertEqual(row["forecast_ns"], row["transfer_forecast_ns"])
        base = fitted.predict(model, {"17887": 16})
        new = fitted.predict(model, {"17887": 16, "17532": 7777})
        self.assertEqual(new["forecast_ns"], base["forecast_ns"] + 7777*float(fitted.SLOPE))
        with patch.object(fitted.old_operator, "measure", side_effect=AssertionError("unknown ELF reached launcher")):
            with self.assertRaisesRegex(ValueError, "residue executable"):
                fitted.measure(model, Path(sys.executable), Path("/absent-runtime"), io.BytesIO(b"0 1\n1\n"))

    def test_budget_gate_includes_tolerance_and_excludes_worst_boundary(self):
        self.assertTrue(passes(dict(cases=12, within_20_percent=10, worst_absolute_relative_error=.34999)))
        self.assertFalse(passes(dict(cases=12, within_20_percent=10, worst_absolute_relative_error=.35)))
        self.assertFalse(passes(dict(cases=12, within_20_percent=9, worst_absolute_relative_error=.25)))

    def test_scoring_requires_complete_trials_and_frozen_profiles(self):
        corpus = json.loads(fitted.checked(HERE / "registration.json", PANEL_SHA))["cases"]
        capture = json.loads(fitted.checked(HERE / "capture.json", CAPTURE_SHA))
        rows = []
        for case in corpus:
            name = case["case"]
            frozen = capture[name]
            for mode, n in (("native", 7), ("histogram", 2)):
                for rep in range(n):
                    row = dict(graph=name, solver="residue", stdout_sha256=case["stdout_sha256"], rep=rep,
                               mode=mode, cpu_ns=round(frozen["forecast_ns"]))
                    if mode == "histogram":
                        row["sites"] = {"17887": frozen["hot_visits"], "17532": frozen["fallback_visits"]}
                    rows.append(row)
        out = score(rows, corpus)
        self.assertTrue(out["fitted_meets_boot_gate"])
        self.assertEqual(out["overall"]["fitted"]["within_20_percent"], 12)
        with self.assertRaises(ValueError):
            score(rows[:-1], corpus)
        with self.assertRaises(ValueError):
            score(rows + [rows[-1]], corpus)
        rows[-1]["sites"]["17532"] += 1
        with self.assertRaisesRegex(ValueError, "blind CLI receipt"):
            score(rows, corpus)

    @unittest.skipUnless(os.environ.get("DURANTE_COIN_SOLVER_REGISTERED"), "requires the registered runtime and residue ELF")
    def test_actual_command_and_wrong_registered_program(self):
        root = Path(os.environ["DURANTE_COIN_SOLVER_REGISTERED"])
        cmd = [sys.executable, "-B", HERE / "model.py", "--registered-files", root, "--stdin", "-", "--executable"]
        data = b"350001 6\n350001 1 7 31 127 511\n"
        run = subprocess.run([*cmd, root / "bin/residue"], input=data, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        row = json.loads(run.stdout)
        self.assertEqual((row["forecast_ns"], row["fallback_visits"]), (row["heap_forecast_ns"], 0))
        wrong = subprocess.run([*cmd, root / "bin/bundles"], input=data, capture_output=True, timeout=30)
        self.assertEqual((wrong.returncode, wrong.stdout), (2, b""))
        self.assertIn(b"residue executable", wrong.stderr)


if __name__ == "__main__":
    unittest.main()
