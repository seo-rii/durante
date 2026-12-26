"""Do not give a missed input credit just because the peak crosses the limit."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_load_pilots as study
from collect import Invalid


class PairedReadDevelopment(TestCase):
    def test_confirm_the_late_input_separately_from_the_peak(self):
        result = study.score()
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertTrue(result["development_only"])
        self.assertEqual(result["studies"].keys(), study.CANDIDATES.keys())
        for name, wrong, confirmed, missed in (("pair", 14, 23, 3), ("cold", 13, 23, 3),
                                                ("changed", 12, 23, 2), ("page", 10, 25, 0)):
            record = result["studies"][name]
            self.assertEqual(record["direct"]["launches"], 1536)
            pooled = record["results"]["pooled"]
            self.assertEqual(pooled["input_limits"]["correct_out_of_four"]["plus"], [wrong, 0, 0, 0, 490 - wrong])
            self.assertEqual(pooled["submissions"]["correct_out_of_four"]["plus"], [missed, 0, 0, 0, 64 - missed])
            counts = record["timeout_inputs"]["pooled"]
            self.assertEqual(counts["submission_timeouts"], 27)
            expected = dict(missed=missed, confirmed=confirmed, mixed_only=27 - missed - confirmed, passing_only=0)
            self.assertEqual(counts["clients"]["plus"]["runs"], [expected] * 4)
            self.assertEqual(sum(record["ready"]["submissions"]["correct_out_of_four"]["plus"]), 60)

    def test_missing_or_wrong_pilot(self):
        with self.assertRaises(Invalid):
            study.comparison("pair", [{}])
        with self.assertRaises(Invalid):
            study.comparison("independent", [{}, {}])
        with patch.object(study.trial_counters, "pinned", return_value={}), self.assertRaises(Invalid):
            study.score()
