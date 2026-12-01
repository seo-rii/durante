import copy
import json
from pathlib import Path
import sys
import unittest

TEST_DIR = Path(__file__).resolve().parents[1] / "experiments/java_timing"
sys.path.insert(0, str(TEST_DIR))
import page_tracking


class JavaPageTrackingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = json.loads((TEST_DIR / "evidence/page-tracking.json").read_bytes())["samples"]

    def test_recorded_medians_and_answers(self):
        self.assertEqual(page_tracking.validate(self.samples), {
            "bfs_grid": {"native": 170435, "region": 7436067, "page": 3078603},
            "dijkstra": {"native": 193260, "region": 8173496, "page": 3225469},
        })

    def test_incomplete_or_failed_trial_has_no_median(self):
        for change in ("missing", "wrong_mode", "unverified"):
            with self.subTest(change=change):
                rows = copy.deepcopy(self.samples)
                if change == "missing":
                    rows.pop()
                elif change == "wrong_mode":
                    rows[1]["mode"] = "region"
                else:
                    rows[1]["end"]["valid"] = False
                with self.assertRaises(ValueError):
                    page_tracking.validate(rows)
