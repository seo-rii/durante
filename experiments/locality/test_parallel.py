"""The late threaded and SIMD captures must stay separate from calibration."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from experiments.locality import default_model as model, parallel, validation


class CaptureSchema(TestCase):
    def test_old_observation_cannot_use_the_new_holdout_header(self):
        from experiments.locality.test_working_set import synthetic_run

        row = synthetic_run(dict(case="parallel", binary_sha256="elf", input_sha256="input"))
        row["activity"] = dict(dict.fromkeys(model.native.ACTIVITY, 0), version=1)
        header = {k: v for k, v in parallel.revision.engine().items() if k != "v14"}
        header.update(clock=True, client_options=["-rep_bytes"])
        with mock.patch.object(model.native, "load", return_value=(header, [row])), \
                self.assertRaisesRegex(ValueError, "activity"):
            parallel.load()


class ParallelHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = parallel.load()
        cls.meta, *cls.observations = map(json.loads, parallel.INPUTS.read_bytes().splitlines())

    def test_balanced_disjoint_registrations(self):
        self.assertEqual(model.fingerprint([self.meta, *self.observations]),
                         "a1c0a883db9876935c42940b5b69364475cd32b3797840d024bd0b95a6c942c7")
        for key in model.IDENTIFIERS:
            expected = 8 if key in ("problem", "binary_sha256", "source_sha256") else 64
            self.assertEqual(len({r[key] for r in self.rows}), expected, key)
        self.assertEqual(Counter((r["language"], r["category"]) for r in self.rows),
                         {(lang, group): 16 for lang in ("RUST2024", "CPP20") for group in ("thread", "simd")})
        self.assertTrue(all(len(r["gce_samples_ns"]) == 7 for r in self.rows))

    def test_no_label_or_local_timing_affects_a_prediction(self):
        prices = {"ordinary": model.read_model()}
        other = [dict(r, problem="unseen", language="unknown", category="other", cpu_ns=1,
                      wall_ns=1, gce_samples_ns=[1] * 7, input_sha256="0" * 64) for r in self.rows]
        self.assertEqual(validation.times(other, prices), validation.times(self.rows, prices))

    def test_registered_reference_and_engine_required(self):
        def load(meta, rows):
            path.write_text("".join(json.dumps(r) + "\n" for r in [meta, *rows]))
            parallel.load(path)

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "observations.jsonl"
            for key, value in (("client", model.read_model()["engine"]["client"]), ("core", "changed"),
                               ("clock", 1), ("client_options", []), ("aslr_disabled", False)):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    load(self.meta | {key: value}, self.observations)
            first, *rest = self.observations
            for key, value in (("gce_samples_ns", [1] * 7), ("binary_sha256", "0" * 64),
                               ("activity", {}), ("arm", "v14"), ("instructions", False)):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    load(self.meta, [first | {key: value}, *rest])
            with self.assertRaises(ValueError):
                load(self.meta, rest)
            with self.assertRaises(ValueError):
                load(self.meta, [{k: v for k, v in r.items() if k != "activity"} for r in self.observations])

    def test_reused_problem_or_nested_request_is_rejected(self):
        for duplicate in ({"problem": self.rows[0]["problem"]},
                          {"limits": [{"request_sha256": self.rows[0]["request_sha256"]}]}):
            with self.subTest(duplicate=duplicate), mock.patch.object(
                    parallel.transfer_limits, "validate", return_value=[duplicate]):
                with self.assertRaisesRegex(ValueError, "overlap|reused"):
                    parallel.load()
