"""Use identical executables, answers and inputs throughout both grids."""
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, trial_limits as limits, trial_owner_span as study,
               trial_owner_windows as windows, trial_ready as worker, trial_ready_windows as earlier)
from collect import Invalid


class OwnerAndSpan(TestCase):
    def test_fresh_inputs_and_answers_in_both_cpu_orders(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2690, cases=64, binaries=8, inputs=16))
        self.assertEqual(study.GROUPS, ("owner-span-native", "owner-span"))
        self.assertEqual(study.BATCH.deadlines, (2, 4, 8, 16, 32, 64, 128, 256))
        specs = limits.registered(study.BATCH)
        self.assertEqual(len({d for s in specs for d in s["fixed"]}), 512)
        direct = study.cases()
        self.assertEqual(model.fingerprint(direct), study.DIRECT)
        self.assertEqual({r["name"]: (r["binary"], r["stdin"], r["stdout"]) for r in direct},
                         {s["case"]: (s["binary_sha256"], s["input_sha256"], s["expected_sha256"])
                          for s in specs})
        native, metered = study.GROUPS
        reverse = [specs[i ^ 1] for i in range(len(specs))]
        for cpu in (0, 2):
            self.assertEqual(worker.schedule(native, cpu), specs)
            self.assertEqual(worker.schedule(metered, cpu), reverse + specs if cpu else specs + reverse)
        with self.assertRaisesRegex(Invalid, "unregistered build"):
            worker.recording({}, set(), ready=True, pair=("routing-sum-native", metered))
        with self.assertRaisesRegex(Invalid, "unregistered build"):
            worker.recording({}, set(), ready=False, pair=study.GROUPS)

    def test_only_the_controls_can_be_shared(self):
        self.assertEqual(windows.BATCHES, (study.BATCH,))
        self.assertEqual(windows.DEADLINES, (12, 20, 24, 28, 256))
        selected, rows = windows.registered()
        self.assertEqual(selected, dict(grids={k: list(windows.DEADLINES) for k in ("lastowner", "shortspan")}))
        specs = limits.registered(study.BATCH)
        self.assertEqual(len(rows), 64)
        for row, spec in zip(rows, specs, strict=True):
            self.assertEqual(dict(row, fixed=spec["fixed"]), spec)
            self.assertEqual(tuple(row["fixed"]), windows.DEADLINES)
            self.assertEqual(row["fixed"][256], spec["fixed"][-1])
        hashes = {d for row in rows for d in row["fixed"].values()}
        self.assertEqual(len(hashes), 320)
        self.assertEqual(hashes.intersection(d for spec in specs for d in spec["fixed"]),
                         {spec["fixed"][-1] for spec in specs})

    def test_foreign_requests_and_another_study_cannot_replace_this_plan(self):
        with patch.object(windows, "REQUESTS_SHA256", earlier.REQUESTS_SHA256), self.assertRaises(Invalid):
            windows.registered()
        with self.assertRaisesRegex(Invalid, "plan"):
            earlier.load(windows.BATCHES, earlier.REGISTRATION, earlier.REQUESTS_SHA256)
        specs = limits.registered(study.BATCH)
        specs[0]["expected_sha256"] = "0" * 64
        with patch.object(limits, "registered", return_value=specs), self.assertRaisesRegex(Invalid, "cases"):
            study.cases()
