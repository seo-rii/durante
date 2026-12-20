"""Keep the shortcut comparison tied to the selected window inputs and both CPU archives."""
from unittest import TestCase
from unittest.mock import patch, sentinel

from . import default_model as model, trial_entry, trial_run, trial_window_speed as speed
from collect import Invalid


class WindowSpeed(TestCase):
    def test_registered_subset_and_clients(self):
        panel = speed.PANEL
        self.assertEqual(panel.cpus, (1, 3))
        candidate = "6a896c8ac116ac7e00a5d0adbabcbad8ae5640eab41f580d2bfbfc10a25615ed"
        self.assertEqual(panel.clients, dict(base=trial_run.BACKPORT_LOOP_ROWS, plus=candidate))
        self.assertEqual(panel.registration,
                         "afa0cb9709a2db5f2da05ad625f36f29827009b14cba796ace87c8e7f7fcae9a")
        specs = speed.cases()
        names = {s["name"] for s in specs}
        self.assertEqual(len(names), 1408)
        self.assertEqual(model.fingerprint(specs), panel.registration)
        self.assertEqual(specs, [s for s in trial_entry.cases() if s["name"] in names])

    def test_reject_substituted_answer_or_rebuilt_binary(self):
        plan, requests = speed.windows.registered()
        changed = [dict(requests[0], expected_sha256="0" * 64), *requests[1:]]
        altered = patch.object(speed.windows, "registered", return_value=(plan, changed))
        with altered, self.assertRaises(Invalid):
            speed.cases()
        specs = speed.cases()
        rebuilt = [dict(specs[0], binary="0" * 64), *specs[1:]]
        with patch.object(trial_entry, "cases", return_value=rebuilt), self.assertRaises(Invalid):
            speed.cases(sentinel.root)

    def test_reject_wrong_cpu_or_archive(self):
        for cpu in (True, 1.0, 0, 2):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                speed.read(cpu)
        with patch.dict(speed.PINS, {1: speed.PINS[3]}), self.assertRaises(Invalid):
            speed.read(1)

    def test_flip_requires_strictly_exceeding_the_limit_on_one_side(self):
        grids = {"p": {2, 8}}
        at = dict(case="p/x/a", worker_ns=2_000_000)
        below = dict(at, worker_ns=1_999_999)
        above = dict(at, worker_ns=2_000_001)
        self.assertEqual(speed.changes([(below, at), (at, above), (above, at)], grids),
                         dict(comparisons=6, flips=2))
        with self.assertRaisesRegex(Invalid, "paired"):
            speed.changes([(at, dict(above, case="p/x/b"))], grids)

    def test_replay_both_orders_and_repetitions(self):
        report = speed.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertIs(report["trusted_verdict_eligible"], False)
        self.assertEqual((report["launches"], report["problems"], report["faster_problems"]), (11264, 48, 18))
        self.assertEqual(set(report["cpus"]), {1, 3})
        for cpu, flips in ((1, 3), (3, 6)):
            row = report["cpus"][cpu]
            self.assertEqual(row["cost"]["cases"], 1408)
            for key in ("between", "within"):
                self.assertEqual((row[key]["comparisons"], row[key]["flips"]), (28568, flips))
        combined = report["combined"]
        self.assertEqual((combined["cases"], combined["faster"]), (1408, 647))
        self.assertEqual(combined["total"]["base"]["cpu_ns"], 661_411_662_000)
        self.assertEqual(combined["total"]["plus"]["cpu_ns"], 665_800_819_000)
