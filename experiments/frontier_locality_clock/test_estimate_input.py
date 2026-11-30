"""Check the single-pass operator against both registered collectors."""
from hashlib import sha256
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
from experiments.frontier_fill_clock import estimate_input as original
from experiments.frontier_locality_clock import corpus, estimate_input as single, input_profile, score
from experiments.frontier_locality_clock.collect_historical import REGISTRATIONS
from experiments.frontier_locality_clock.observation import parse_report
from experiments.frontier_locality_clock.single_pass.model import MODEL_FILE, MODEL_SHA256, load_model

REGISTERED = os.getenv("DURANTE_FRONTIER_REGISTERED")
CLIENT = os.getenv("DURANTE_FRONTIER_SINGLE_PASS")


class ReportTest(unittest.TestCase):
    def test_frozen_prices_match_independent_archive_calibration(self):
        model = load_model()
        measured = score.calibration()
        self.assertEqual(model["knots"], [{k: knot[k] for k in ("fill_visits", "startup_ns")} for knot in measured["knots"]])
        for field in ("queue_site", "fill_site", "read_site", "eligible_site", "sets", "line_bytes",
                      "ns_per_queue_visit", "prices"):
            self.assertEqual(model[field], measured[field], field)

    def test_missing_and_changed_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model-v1.json"
            with self.assertRaisesRegex(ValueError, "missing frozen frontier model"):
                load_model(path)
            data = json.loads(MODEL_FILE.read_bytes())
            data["model"]["ns_per_queue_visit"] += 0.001
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "digest does not match"):
                load_model(path)

    def test_archived_operator_identity(self):
        # Aonohako's published transfer receipts identify this script by content.
        self.assertEqual(sha256(Path(original.__file__).read_bytes()).hexdigest(),
                         "7b57cd9a3156aef586228918715076c5aaa85fdc149cd6f6b32d8dfaecbbce0a")

    def test_invalid_combined_reports(self):
        locality = dict(schema=1, complete=True, cpuid_profile="x86-64-v2", pid=99, threads=1,
                        read_site=16024, line_bytes=64, sets=512, reads=5, misses=2)
        valid = dict(queue_site=16013, queue_visits=6, fill_site=919126, fill_visits=77, locality=locality)
        self.assertEqual(single.parse_combined(json.dumps(valid), 99), valid)
        for change in ({"queue_site": 42}, {"fill_site": 42}, {"queue_visits": True}, {"fill_visits": -1},
                       {"queue_visits": 4}, {"queue_visits": 2**62}, {"fill_visits": 2**64-1},
                       {"locality": locality | {"pid": 100}}, {"extra": 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                single.parse_combined(json.dumps(valid | change), 99)
        with self.assertRaises(ValueError):
            single.parse_combined(json.dumps(valid).replace('"misses":', '"misses":2,"misses":'), 99)


@unittest.skipUnless(REGISTERED, "requires the original six frontier runtime files")
class BoundsOperator(unittest.TestCase):
    def test_bounds_only_prices_all_18_frozen_inputs_without_new_client(self):
        expected = json.loads((HERE / "predictions.json").read_bytes())
        with tempfile.TemporaryDirectory() as temp:
            original_six = Path(temp).resolve()
            original.install_registered_files(Path(REGISTERED), original_six)
            self.assertEqual(len([p for p in original_six.rglob("*") if p.is_file()]), 6)
            for case in corpus.cases():
                with self.subTest(case=case["case"]):
                    frozen = expected[case["case"]]
                    result = single.estimate(original_six, None, io.BytesIO(case["stdin"].encode()), bounds_only=True)
                    self.assertEqual(result["stdin_sha256"], frozen["input_sha256"])
                    self.assertEqual((result["eligible_visits"], result["bounds_rejections"]),
                                     (frozen["reads"], frozen["queue_visits"] - frozen["reads"]))
                    self.assertEqual(result["forecast_ns"], frozen["forecast_ns"][score.BASELINE])
                    self.assertEqual(result["comparison_forecasts_ns"],
                                     {"bounds_rejections": frozen["forecast_ns"]["bounds_rejections"]})


@unittest.skipUnless(REGISTERED and CLIENT, "configure CTest with the registered ELF, runtime and reference probes")
class SinglePassOperator(unittest.TestCase):
    def test_every_mode_runs_without_opening_trial_archives(self):
        data = b"350001 6\n350001 1 7 31 127 511\n"
        with patch("tarfile.open", side_effect=AssertionError("operator opened a trial archive")):
            for client, comparisons, bounds in ((CLIENT, False, False), (CLIENT, True, False), (None, False, True)):
                result = single.estimate(Path(REGISTERED), client, io.BytesIO(data), comparisons, bounds)
                self.assertEqual(result["forecast_model_sha256"], MODEL_SHA256)

    def test_three_collectors_agree_on_all_46_inputs(self):
        original_model = score.calibration()
        compact_model = load_model()
        predictions = json.loads((HERE / "predictions.json").read_bytes())
        prior = json.loads((HERE / "historical.json").read_bytes())
        old = {r["case"]: r for rows in prior["panels"].values() for r in rows}
        inputs = [r for cases, _digest in REGISTRATIONS.values() for r in cases()] + corpus.cases()
        self.assertEqual((len(inputs), len(old), len(predictions)), (46, 28, 18))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            original.install_registered_files(Path(REGISTERED), root)
            standalone = "profile/libfrontier_locality.so"
            input_profile.copy_checked(Path(REGISTERED) / standalone, root / standalone, score.CLIENT_SHA, standalone)
            input_profile.copy_checked(CLIENT, root / single.CLIENT_NAME, single.CLIENT_SHA256, single.CLIENT_NAME)
            for case in inputs:
                with self.subTest(case=case["case"]):
                    records = {}
                    for name, client, parser in (("single", single.CLIENT_NAME, single.parse_combined),
                                                 ("histogram", "profile/libloop_profile.so", original.parse_histogram),
                                                 ("locality", standalone, parse_report)):
                        ins, outs, records[name] = input_profile.profile_input(
                            root, io.BytesIO(case["stdin"].encode()), root / client, parser)
                        self.assertEqual((ins, outs), (case["input_sha256"], case["stdout_sha256"]))
                        (root / "histogram.json").unlink()
                    merged, sites, locality = records["single"], records["histogram"], records["locality"]
                    q, f = merged["queue_visits"], merged["fill_visits"]
                    r, m = merged["locality"]["reads"], merged["locality"]["misses"]
                    self.assertEqual((q, f), (sites.get("16013", 0), sites.get("919126", 0)))
                    self.assertEqual((r, m), (locality["reads"], locality["misses"]))
                    self.assertEqual(r, sites.get(score.ELIGIBLE, 0))
                    rederived = score.forecast(original_model, q, f, r, m)
                    self.assertEqual(score.forecast(compact_model, q, f, r, m), rederived)
                    name = case["case"]
                    if name in predictions:
                        frozen = predictions[name]
                        self.assertEqual([q, f, r, m],
                                         [frozen[k] for k in ("queue_visits", "fill_visits", "reads", "misses")])
                        self.assertEqual(rederived, frozen["forecast_ns"])
                    else:
                        self.assertEqual((r, m), (old[name]["reads"], old[name]["misses"]))

    def test_cli_preserves_baseline_and_refuses_changed_client_or_failed_input(self):
        def cli(data, *opts, client=CLIENT):
            return subprocess.run(
                [sys.executable, "-B", HERE / "estimate_input.py", "--registered-files", REGISTERED,
                 "--client", client, "--stdin", "-", *opts], input=data, capture_output=True, timeout=30)

        data = b"350001 6\n350001 1 7 31 127 511\n"
        run = cli(data)
        self.assertEqual(run.returncode, 0, run.stderr)
        obj = json.loads(run.stdout)
        reference = original.estimate(Path(REGISTERED), io.BytesIO(data))
        self.assertEqual({k: obj[k] for k in reference}, reference)
        self.assertNotIn("comparison_forecasts_ns", obj)
        self.assertEqual((obj["reads"], obj["misses"], obj["observer_sha256"]), (6, 4, single.CLIENT_SHA256))
        self.assertEqual(obj["forecast_model_sha256"], MODEL_SHA256)
        launch = cli(data, "--locality-comparisons")
        self.assertEqual(launch.returncode, 0, launch.stderr)
        compared = json.loads(launch.stdout)
        self.assertEqual(compared["comparison_forecasts_ns"][score.BASELINE], obj["forecast_ns"])
        self.assertEqual(set(compared["comparison_forecasts_ns"]), set(score.MODELS))
        self.assertEqual(compared["stdin_sha256"], sha256(data).hexdigest())
        bounds_cli = [sys.executable, "-B", single.__file__, "--registered-files", REGISTERED,
                   "--stdin", "-", "--bounds-comparison"]
        bounds_only = subprocess.run(bounds_cli, input=data, capture_output=True, timeout=30)
        self.assertEqual(bounds_only.returncode, 0, bounds_only.stderr)
        bounds = json.loads(bounds_only.stdout)
        self.assertEqual(bounds["forecast_model_sha256"], MODEL_SHA256)
        self.assertEqual(bounds["forecast_method"], score.BASELINE)
        self.assertEqual(bounds["observer_sha256"], sha256((Path(REGISTERED) / "profile/libloop_profile.so").read_bytes()).hexdigest())
        self.assertEqual({k: bounds[k] for k in reference}, reference)
        self.assertEqual(bounds["comparison_forecasts_ns"],
                         {"bounds_rejections": compared["comparison_forecasts_ns"]["bounds_rejections"]})
        self.assertEqual((bounds["eligible_site"], bounds["eligible_visits"], bounds["bounds_rejections"]), (16027, 6, 0))
        outside = cli(b"12000000 2\n12000000 1\n", "--locality-comparisons")
        self.assertEqual(outside.returncode, 0, outside.stderr)
        obj = json.loads(outside.stdout)
        self.assertEqual(obj["state"], "outside_fill_range")
        self.assertIsNone(obj["forecast_ns"])
        self.assertEqual(obj["comparison_forecasts_ns"], dict.fromkeys(score.MODELS))
        bounds_outside = subprocess.run(bounds_cli, input=b"12000000 2\n12000000 1\n", capture_output=True, timeout=30)
        self.assertEqual(bounds_outside.returncode, 0, bounds_outside.stderr)
        self.assertEqual(json.loads(bounds_outside.stdout)["comparison_forecasts_ns"], {"bounds_rejections": None})
        bad = cli(b"-1 1\n1\n")
        self.assertEqual((bad.returncode, bad.stdout), (2, b""))
        changed = cli(data, client=__file__)
        self.assertEqual((changed.returncode, changed.stdout), (2, b""))
        self.assertIn(b"registered file does not match", changed.stderr)

    def test_client_checks_all_sites_even_with_no_search(self):
        for changed in (0x3e8d, 0xe0656, 0x3e98):
            with self.subTest(offset=changed), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                original.install_registered_files(Path(REGISTERED), root)
                input_profile.copy_checked(CLIENT, root / single.CLIENT_NAME, single.CLIENT_SHA256, single.CLIENT_NAME)
                with (root / "bin/frontier").open("r+b") as stream:
                    stream.seek(changed)
                    stream.write(b"\x90")
                with self.assertRaisesRegex(ValueError, "registered machine code"):
                    input_profile.profile_input(root, io.BytesIO(b"0 1\n1\n"), root / single.CLIENT_NAME, single.parse_combined)


if __name__ == "__main__":
    unittest.main()
