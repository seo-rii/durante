"""Replay short guarded updates against Indexed on the same worker decisions."""
from unittest import TestCase
from unittest.mock import patch

from . import page_marks, trial_counters, trial_indexed, trial_short as study
from collect import Invalid


class Short(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.score()

    def test_same_clock_recovers_the_short_dispersed_order_on_both_cpus(self):
        self.assertEqual(self.report["authority"], "diagnostic_only")
        self.assertEqual(self.report["clients"], study.CLIENTS)
        self.assertEqual(self.report["launches"], 4704)
        readings = self.report["readings"]
        self.assertEqual(len(readings), 196)
        for n in (4096, 32768, 262144):
            methods = [readings[f"colors/rust-{name}/{n}/dispersed"] for name in ("histogram", "merge")]
            for table, merge in zip(*methods, strict=True):
                self.assertGreater(table["target_x2"], merge["target_x2"])
                self.assertGreater(table["plus"], merge["plus"])
                if n == 4096:
                    self.assertLess(table["base"], merge["base"])
                    self.assertGreater(table["target_x2"], 2 * 8_000_000)
                    self.assertGreater(table["plus"], 8_000_000)
        order = self.report["total"]["agreed_125"]
        self.assertEqual((order["n"], order["base"]["both"], order["plus"]["both"]), (60, 59, 60))

    def test_both_deadline_error_directions_and_sole_finishers(self):
        total = self.report["total"]
        self.assertEqual((total["cases"], total["completed"]), (196, 196))
        for arm, hits, ratios, correct, missed, winners in (
                ("base_projected", 131, 64, 1463, 17, 76), ("plus_projected", 132, 65, 1465, 15, 78)):
            self.assertEqual(total["absolute"][arm]["within"]["130"], hits)
            self.assertEqual(total["method_ratios"][arm]["within"]["130"], ratios)
            for cpu in study.trial.CPUS:
                row = total["decisions"][f"{arm}_cpu{cpu}"]
                self.assertEqual((row["n"], row["correct"], row["missed_timeouts"], row["false_timeouts"],
                                  row["separated"], row["winners"]), (1501, correct, missed, 21, 102, winners))
        for name in ("access", "transfers", "arrays"):
            decisions = self.report["batches"][name]["decisions"]
            for cpu in study.trial.CPUS:
                self.assertEqual(decisions[f"base_projected_cpu{cpu}"], decisions[f"plus_projected_cpu{cpu}"])

    def test_unguarded_assembly_keeps_its_estimates(self):
        control = self.report["control"]
        self.assertEqual(control["launches"], 384)
        for args in page_marks.SAMPLES:
            key = "page_marks/" + page_marks.label(*args)
            methods = [control["arms"][arm]["timings"][key] for arm in study.CLIENTS]
            for before, after in zip(*methods, strict=True):
                self.assertEqual(before["work"], after["work"])
                self.assertEqual(before["estimates"], after["estimates"])

    def test_previous_captures_cannot_replace_either_arm_or_control(self):
        with patch.object(study.revision, "read", return_value=trial_indexed.read(0)):
            with self.assertRaisesRegex(Invalid, "different Short measurements"):
                study.read(0)
        with self.assertRaisesRegex(Invalid, "different clients"):
            trial_indexed.score(clients=study.CLIENTS, reader=study.read)
        self.assertEqual(page_marks.STUDY.clients, trial_indexed.CLIENTS)

    def test_go_vectors_cover_every_paired_capture(self):
        batches = list(trial_counters.batches("short"))
        self.assertEqual(len(batches), 22)
        self.assertEqual(sum(len(rows) for _, rows in batches), 1696)
        for label, rows in batches:
            self.assertEqual({r["arm"] for r in rows}, {"base", "plus"}, label)

    def test_fresh_votes_stay_separate_and_expose_the_native_reversal(self):
        repeat = self.report["repeat_density"]
        self.assertEqual((repeat["completed"], repeat["shared"], len(repeat["changed"])), (48, 358, 7))
        self.assertIn(dict(case="colors/rust-histogram/4096/dispersed", limit_ms=8,
                           before=study.limits.votes.TLE, after=study.limits.votes.AC), repeat["changed"])
        order = repeat["agreed_125"]
        self.assertEqual((order["n"], order["base"]["both"], order["plus"]["both"]), (14, 12, 13))
        for cpu in study.trial.CPUS:
            for arm, missed, false in (("base", 4, 2), ("plus", 3, 3)):
                score = repeat["decisions"][f"{arm}_projected_cpu{cpu}"]
                self.assertEqual((score["n"], score["correct"], score["missed_timeouts"], score["false_timeouts"]),
                                 (365, 359, missed, false))
        times = repeat["worker_ns"]
        for n in (4096, 32768, 262144):
            a, b = [times[f"colors/rust-{m}/{n}/dispersed"] for m in ("histogram", "merge")]
            for histogram, merge in zip(a, b, strict=True):
                self.assertEqual(histogram < merge, n == 262144)

    def test_repeat_refuses_the_original_receipts(self):
        batch = study.limits.DENSITY
        recordings = [study.limits.read(cpu, batch) for cpu in study.trial.CPUS]
        with patch.object(study.limits, "registered", return_value=[]), \
             patch.object(study.limits, "read", side_effect=recordings), \
             patch.object(study.revision, "read", side_effect=recordings):
            with self.assertRaisesRegex(Invalid, "different repeated worker"):
                study.repeat_density()
