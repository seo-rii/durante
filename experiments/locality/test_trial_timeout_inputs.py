"""Check which input causes each predicted submission timeout."""
from unittest import TestCase

from .device_votes import AC, TLE
from .trial_timeout_inputs import compare
from collect import Invalid


FAILED, SPLIT, PASSED = ("q/gcc-method/1/" + suffix for suffix in ("a", "b", "c"))


def sample(width):
    held = width - 1
    votes = {
        (FAILED, 2): dict(cpu0=[AC] + [TLE] * held, cpu2=[AC] + [TLE] * held),
        (SPLIT, 2): dict(cpu0=[TLE] + [TLE] * held, cpu2=[AC] + [TLE] * (held - 1) + [AC]),
        (PASSED, 2): dict(cpu0=[TLE] + [AC] * held, cpu2=[TLE] + [AC] * held),
    }
    at, over = 2_000_000, 2_000_001
    readings = {
        "installed": {name: [over] * 4 for name, _ in votes},
        "base": {name: [at] * 4 for name, _ in votes},
        "plus": {FAILED: [at, over, at, at], SPLIT: [at, over, over, at], PASSED: [at, over, over, over]},
    }
    return votes, readings


class TimeoutInputs(TestCase):
    def test_match_the_same_input_in_each_run(self):
        categories = ("missed", "confirmed", "mixed_only", "passing_only")
        for width in (3, 5):
            result = compare(*sample(width))
            self.assertEqual(result["submission_timeouts"], 1)
            expected = dict(installed=["confirmed"] * 4, base=["missed"] * 4,
                            plus=categories, native=["mixed_only", "passing_only"])
            for arm, outcomes in expected.items():
                with self.subTest(width=width, arm=arm):
                    stats = result["clients"][arm]
                    self.assertEqual(stats["runs"], [{k: int(k == label) for k in categories}
                                                     for label in outcomes])
                    self.assertEqual(len(stats["unmatched"]), int(arm in ("plus", "native")))

    def test_one_dissent_in_eight_held_votes_excludes_a_submission(self):
        votes, readings = sample(5)
        votes[FAILED, 2]["cpu2"][-1] = AC
        result = compare(votes, readings)
        self.assertEqual(result["submission_timeouts"], 0)
        for stats in result["clients"].values():
            self.assertFalse(stats["unmatched"])
            self.assertFalse(any(sum(run.values()) for run in stats["runs"]))

    def test_reject_incomplete_runs_and_deadline_grids(self):
        votes, readings = sample(3)
        missing = {k: v for k, v in readings["plus"].items() if k != PASSED}
        for wrong in (missing, readings["plus"] | {FAILED: [1] * 3}, readings["plus"] | {FAILED: [1] * 5}):
            with self.assertRaises(Invalid):
                compare(votes, dict(readings, plus=wrong))
        with self.assertRaises(Invalid):
            compare(votes, {k: v for k, v in readings.items() if k != "base"})
        cell = votes[FAILED, 2]
        for bad in ({(FAILED, 2): dict(cpu0=cell["cpu0"])},
                    {(FAILED, 2): dict(cell, cpu2=[AC, TLE])},
                    {(FAILED, 2): dict(cell, cpu2=[AC] + [TLE] * 4)},
                    {(FAILED, 4): cell}):
            with self.assertRaises(Invalid):
                compare(votes | bad, readings)
