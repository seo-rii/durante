"""Check both deadline grids and the worker orders for the two new lookups."""
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, trial_checked_windows as windows, trial_ids_steps as study,
               trial_limits as limits, trial_owner_windows as earlier, trial_ready as worker)
from collect import Invalid


class IdsAndSteps(TestCase):
    def test_independent_cases_and_both_worker_orders(self):
        self.assertEqual(study.registrations(), dict(previous_cases=2754, cases=64, binaries=8, inputs=16))
        self.assertEqual(study.GROUPS, ("ids-steps-native", "ids-steps"))
        specs = limits.registered(study.BATCH)
        direct = study.cases()
        self.assertEqual(model.fingerprint(direct), study.DIRECT)
        self.assertEqual({r["name"]: (r["binary"], r["stdin"], r["stdout"]) for r in direct},
                         {s["case"]: (s["binary_sha256"], s["input_sha256"], s["expected_sha256"])
                          for s in specs})
        native, metered = study.GROUPS
        swapped = [specs[i ^ 1] for i in range(len(specs))]
        for cpu in (0, 2):
            self.assertEqual(worker.schedule(native, cpu), specs)
            self.assertEqual(worker.schedule(metered, cpu), swapped + specs if cpu else specs + swapped)
        with self.assertRaisesRegex(Invalid, "unregistered build"):
            worker.recording({}, set(), ready=True, pair=("owner-span-native", metered))
        with self.assertRaisesRegex(Invalid, "unregistered build"):
            worker.recording({}, set(), ready=False, pair=study.GROUPS)

    def test_only_the_256_ms_controls_are_reused(self):
        self.assertEqual(study.BATCH.deadlines, (2, 4, 8, 16, 32, 64, 128, 256))
        self.assertEqual(windows.BATCHES, (study.BATCH,))
        self.assertEqual(windows.DEADLINES, (12, 20, 24, 28, 256))
        selected, rows = windows.registered()
        self.assertEqual(selected, dict(grids={k: list(windows.DEADLINES) for k in ("recentids", "twostep")}))
        specs = limits.registered(study.BATCH)
        self.assertEqual(len(rows), 64)
        for row, spec in zip(rows, specs, strict=True):
            self.assertEqual(dict(row, fixed=spec["fixed"]), spec)
            self.assertEqual(tuple(row["fixed"]), windows.DEADLINES)
            self.assertEqual(row["fixed"][256], spec["fixed"][-1])
        regular = {d for spec in specs for d in spec["fixed"]}
        middle = {d for row in rows for d in row["fixed"].values()}
        self.assertEqual((len(regular), len(middle)), (512, 320))
        self.assertEqual(regular & middle, {spec["fixed"][-1] for spec in specs})

    def test_previous_grid_and_changed_answer_are_rejected(self):
        with patch.multiple(windows, REGISTRATION=earlier.REGISTRATION, REQUESTS_SHA256=earlier.REQUESTS_SHA256):
            with self.assertRaisesRegex(Invalid, "plan"):
                windows.registered()
        specs = limits.registered(study.BATCH)
        specs[0]["expected_sha256"] = "0" * 64
        with patch.object(limits, "registered", return_value=specs), self.assertRaisesRegex(Invalid, "cases"):
            study.cases()
