import unittest
from experiments.native_reference_clock.score import rechecks, trial_summary


class BoundaryTest(unittest.TestCase):
    def test_thresholds_ties_and_unstable_primary(self):
        result=trial_summary([95]*7,[100]*7)
        self.assertEqual((result["stable_errors"],result["stable_decisions"]),(7,14))
        result=trial_summary([94]*7,[94,98,99,100,101,104,106])
        self.assertEqual((result["stable_errors"],result["stable_decisions"]),(0,0))

    def test_rerun_only_in_band(self):
        r=rechecks([94,99,100,200,201,202,203],[100]*7)
        self.assertEqual((r["stable"],r["first_errors"],r["adaptive_errors"],r["adaptive_extra_runs"]),(2,1,0,2))
