"""Reproduce paired loops with and without an immediate memory dependency."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations
from unittest import TestCase

from experiments.locality import revision, carry


class Carry(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(carry.ARCHIVE)
        cls.result = carry.score(cls.data)

    def test_same_work_in_all_six_orders(self):
        self.assertEqual(carry.model.fingerprint(self.data), "4aa3970f4079938d23f5103aee3de3b29d899ec0a5b6952affb69c95af16a970")
        self.assertEqual(self.result["launches"], 1620)
        history = defaultdict(list)
        for row in self.data["rows"]:
            history[row["case"]].append(row["variant"])
        self.assertEqual(len(history), 90)
        for labels in history.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))

    def test_store_feeds_the_next_iteration(self):
        for form in carry.FORMS:
            for depth in carry.DEPTHS:
                controls = {row["variant"]: row for row in self.result["cases"]
                            if row["form"] == form and row["depth"] == depth}
                with self.subTest(form=form, depth=depth):
                    self.assertEqual(controls.keys(), set(carry.VARIANTS))
                    self.assertEqual(len({row["before_ns"] for row in controls.values()}), 1)
                    self.assertEqual(controls["alias"]["current_ns"], controls["next"]["current_ns"])
                    if depth > 1:
                        for variant in ("separate", "four", "clear"):
                            self.assertGreater(controls["next"]["current_ns"], controls[variant]["current_ns"])

    def test_rejects_bad_schedule_receipt_or_counters(self):
        with self.assertRaises(ValueError):
            carry.score(dict(self.data, rows=self.data["rows"][:-1]))
        for target, key, value in (("meta", "aslr_disabled", 1), ("meta", "before", "0" * 64),
                                   ("current", "arm", "v14"), ("native", "cpu_ns", True),
                                   ("before", "instructions", 2), ("current", "movs_entries", False)):
            data = deepcopy(self.data)
            row = data["meta"] if target == "meta" else next(r for r in data["rows"] if r["variant"] == target)
            row[key] = value
            with self.subTest(target=target, key=key), self.assertRaises(ValueError):
                carry.score(data)

    def test_rejects_drift_and_lost_alias(self):
        for all_runs in (False, True):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["variant"] == "current" and row["case"] == "copy-alias-8":
                    row["activity"]["pressure_x128"] += 1
                    if not all_runs:
                        break
            reason = "lost alias" if all_runs else "unstable"
            with self.subTest(all_runs=all_runs), self.assertRaisesRegex(ValueError, reason):
                carry.score(data)
