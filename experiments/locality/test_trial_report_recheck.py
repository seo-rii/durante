"""Require every matching report and all builds on both original deadline grids."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from . import trial_report_limits, trial_report_recheck as study
from collect import Invalid


class ReportSchedule(TestCase):
    def test_all_original_witnesses_select_exactly_the_registered_grids(self):
        conflicts = trial_report_limits.score()["results"]["report"]["all_runs"]["conflicts"]
        study.verify(conflicts)
        with self.assertRaisesRegex(Invalid, "original conflicts"):
            study.verify(conflicts[:-1])
        with patch.dict(study.GRIDS, {"fractions": [8, 256]}), self.assertRaisesRegex(Invalid, "selection"):
            study.verify(conflicts)

    def test_original_request_hashes_and_all_inputs_including_controls(self):
        specs = study.recheck.registered(dict(grids=study.GRIDS))
        self.assertEqual(Counter(r["problem"] for r in specs), dict(fractions=48, keyslots=40))
        self.assertEqual(len({r["binary_sha256"] for r in specs}), 8)
        self.assertEqual(len({r["packet"] for r in specs}), 88)
        self.assertEqual(sum(6 * len(r["fixed"]) for r in specs), 1056)
        for spec in specs:
            self.assertEqual(list(spec["fixed"]), [4, 256] if spec["problem"] == "fractions" else [16, 256])
