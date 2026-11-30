"""Verify frozen identity, price selection, unsupported binaries and real one-pass profiles."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock import estimate_input as operator
from experiments.coin_solver_clock.model import MODEL_FILE, load_model, predict
from experiments.contest_loop_clock.guest import parse_histogram
from experiments.frontier_locality_clock import estimate_input as frontier

REGISTERED = os.environ.get("DURANTE_COIN_SOLVER_REGISTERED")


class ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model()
        cls.by_name = {s["solver"]: digest for digest, s in cls.model["solvers"].items()}

    def test_model_matches_registered_sources_and_historical_support(self):
        folder = HERE.parent / "contest_loop_clock"
        sources = self.model["sources"]
        for name, key in (("results.json", "loop_results_sha256"), ("registration.json", "loop_registration_sha256"),
                          ("evidence/primary/guest.tar.gz", "loop_primary_archive_sha256")):
            self.assertEqual(sha256((folder / name).read_bytes()).hexdigest(), sources[key])
        registration = json.loads((folder / "registration.json").read_bytes())
        files = {entry["file"]: entry["sha256"] for entry in registration["files"]}
        self.assertEqual(self.model["runtime_files"], {k: v for k, v in files.items()
                                                     if k.startswith("runtime/dynamorio/") or k == "profile/libloop_profile.so"})
        cases = {(r["case"], r["solver"]) for r in registration["cases"] if r["split"] == "history"}
        counts = {solver: [] for solver in self.by_name}
        results = json.loads((folder / "results.json").read_bytes())
        prices = results["primary"]["historical_models"]
        with tarfile.open(folder / "evidence/primary/guest.tar.gz") as archive:
            for trial in map(json.loads, archive.extractfile("output/trials.jsonl")):
                name, solver = trial["graph"], trial["solver"]
                if trial["mode"] != "histogram":
                    continue
                raw = archive.extractfile(f'output/t{trial["index"]:03d}/histogram.json').read()
                self.assertEqual(sha256(raw).hexdigest(), trial["histogram_sha256"])
                sites = parse_histogram(raw, trial["pid"])
                if solver == "residue":
                    self.assertEqual(sites.get(str(self.model["residue_fallback_site"]), 0), 0)
                if (name, solver) in cases:
                    cases.remove((name, solver))
                    counts[solver].append(sites.get(prices[solver]["hottest"], 0))
        self.assertFalse(cases)
        for solver, digest in self.by_name.items():
            with self.subTest(solver=solver):
                self.assertEqual(files["bin/" + solver], digest)
                row = self.model["solvers"][digest]
                self.assertEqual(row["hot_site"], int(prices[solver]["hottest"]))
                self.assertEqual([row["offset_ns"], row["ns_per_hot_visit"]], prices[solver]["prices"]["binary_hot"])
                self.assertEqual(row["hot_range"], [min(counts[solver]), max(counts[solver])])
        for boot in ("primary", "repeat"):
            for cell in results[boot]["cells"]:
                solver = cell["solver"]
                site = prices[solver]["hottest"]
                forecast = predict(self.model, self.by_name[solver], {site: int(cell["hottest_site_visits"])})
                self.assertEqual(forecast["hot_only_forecast_ns"], cell["forecast_ns"]["binary_hot"])

    def test_source_bound_comparator_and_fill_abstention(self):
        uncovered = predict(self.model, self.by_name["residue"], {})
        self.assertEqual((uncovered["hot_only_support"], uncovered["fallback_support"], uncovered["state"]),
                         ("below_historical_range", "historical_no_fallback", "priced"))
        self.assertEqual(uncovered["transfer_forecast_ns"], uncovered["forecast_ns"])
        row = predict(self.model, self.by_name["residue"], {"17887": 900, "17532": 800})
        price = self.model["solvers"][self.by_name["bundles"]]["ns_per_hot_visit"]
        self.assertEqual(row["transfer_forecast_ns"], row["hot_only_forecast_ns"] + 800 * price)
        self.assertEqual(row["fallback_support"], "unobserved_path")
        other = predict(self.model, self.by_name["bundles"], {"16830": 1})
        self.assertIsNone(other["transfer_forecast_ns"])
        outside = predict(self.model, self.by_name["frontier"], {"16013": 6, "919126": 148498, "16027": 6})
        self.assertEqual((outside["state"], outside["forecast_ns"]), ("outside_fill_range", None))
        self.assertGreater(outside["hot_only_forecast_ns"], 0)
        for sites in ({"16013": -1}, {"16013": True}, {"16013": 1, "16027": 2}):
            with self.assertRaises(ValueError):
                predict(self.model, self.by_name["frontier"], sites)

    def test_unsupported_skips_runtime_and_input(self):
        # A real unrelated executable must also be handled without a child process.
        with patch.object(operator, "profile_input", side_effect=AssertionError("unregistered executable launched")):
            result, ins, outs = operator.measure(self.model, Path(sys.executable), Path("/absent-runtime"), None)
        self.assertEqual((result["state"], result["forecast_ns"], result["hot_only_forecast_ns"], ins, outs),
                         ("unsupported_executable", None, None, None, None))
        self.assertIsNone(result["observer_sha256"])

    def test_changed_model_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.json"
            path.write_bytes(MODEL_FILE.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "digest"):
                load_model(path)


@unittest.skipUnless(REGISTERED, "requires the registered runtime, profiler and three exact executables")
class OperatorTest(unittest.TestCase):
    def test_same_input_on_three_relabelled_elfs_with_runtime_only_directory(self):
        root = Path(REGISTERED)
        model = load_model()
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp)
            runtime = private / "runtime-only"
            for name, digest in model["runtime_files"].items():
                operator.copy_checked(root / name, runtime / name, digest, name)
            self.assertFalse((runtime / "bin").exists())
            data = b"350001 6\n350001 1 7 31 127 511\n"
            for digest, identity in model["solvers"].items():
                name = identity["solver"]
                executable = private / "same-name"
                operator.copy_checked(root / "bin" / name, executable, digest, name)
                run = subprocess.run([sys.executable, "-B", HERE / "estimate_input.py", "--executable", executable,
                                      "--registered-files", runtime, "--stdin", "-"], input=data, capture_output=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr)
                result = json.loads(run.stdout)
                with self.subTest(solver=name):
                    self.assertEqual((result["solver"], result["executable_sha256"], result["stdin_sha256"], result["stdout_sha256"]),
                                     (name, digest, sha256(data).hexdigest(), sha256(b"1\n").hexdigest()))
                    if name == "frontier":
                        old = frontier.estimate(root, None, io.BytesIO(data), bounds_only=True)
                        self.assertEqual(result["forecast_ns"], old["comparison_forecasts_ns"]["bounds_rejections"])
                    else:
                        self.assertEqual((result["hot_visits"], result["forecast_ns"]), (0, identity["offset_ns"]))
            broken = b"-1 1\n1\n"
            with self.assertRaisesRegex(ValueError, "profile failed"):
                operator.measure(model, root / "bin/frontier", runtime, io.BytesIO(broken))
            (runtime / "profile/libloop_profile.so").write_bytes(b"changed runtime input")
            with self.assertRaisesRegex(ValueError, "registered file does not match"):
                operator.measure(model, root / "bin/bundles", runtime, io.BytesIO(data))

    def test_changed_executable_between_identification_and_copy_is_refused(self):
        root = Path(REGISTERED)
        model = load_model()
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "submission"
            executable.write_bytes((root / "bin/bundles").read_bytes())
            copy = operator.copy_checked

            def changed(source, target, expected, name):
                if source == executable:
                    executable.write_bytes((root / "bin/residue").read_bytes())
                return copy(source, target, expected, name)

            with patch.object(operator, "copy_checked", changed), self.assertRaisesRegex(ValueError, "submitted executable"):
                operator.measure(model, executable, root, io.BytesIO(b"0 1\n1\n"))


if __name__ == "__main__":
    unittest.main()
