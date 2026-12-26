"""Keep every native receipt independent across both rounds and both grids."""
from unittest import TestCase
from unittest.mock import patch

from . import (revision, trial_links_worker, trial_owner_recordings as study, trial_owner_span,
               trial_owner_windows, trial_ready_window_results as windows, trial_window_repeat)
from collect import Invalid


class OwnerRecordings(TestCase):
    def test_both_rounds_and_controls_are_independent(self):
        seen = set()
        _, specs = trial_owner_windows.registered()
        groups, _, _, meta = trial_links_worker.acquire(
            windows.model.read_model(), registration=trial_owner_span, seen=seen)
        self.assertEqual(set(groups), {"owner-span"})
        self.assertEqual(len(seen), meta["unique_streams"])
        readings = []
        for phase in ("original", "repeat"):
            grid, sources = windows.capture(phase, specs, seen, reader=study.read)
            self.assertEqual(sources, {"wait_rusage": 1920})
            self.assertEqual(len(grid[0]), 320)
            self.assertEqual({k[1] for k in grid[0]}, {12, 20, 24, 28, 256})
            readings.append(grid)
        votes, controls = trial_window_repeat.combine(*readings)
        self.assertEqual(len(controls), 64)
        self.assertTrue(all(len(row) == 8 for row in controls.values()))
        self.assertEqual({case for case, _ in votes}, {s["case"] for s in specs})
        self.assertEqual(len(seen), 10240)
        with self.assertRaisesRegex(Invalid, "reused"):
            windows.capture("repeat", specs, seen, reader=study.read)

    def test_different_cpu_phase_or_problem_cannot_supply_an_archive(self):
        for phase, cpu in (("first", 0), ("repeat", False), ("original", 2.0), ("original", 3)):
            with self.assertRaises(Invalid):
                study.read(phase, cpu)
        for other in (study.read("original", 2), study.read("repeat", 0), windows.read("original", 0)):
            with patch.object(revision, "read", return_value=other), self.assertRaisesRegex(Invalid, "archive"):
                study.read("original", 0)
