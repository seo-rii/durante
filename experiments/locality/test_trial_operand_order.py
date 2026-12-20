"""Check scalar order bounds using all repetitions, including both sides of each direct run."""
from copy import deepcopy
from unittest import TestCase

from . import trial_operand_order as order
from collect import Invalid


class ScalarOrder(TestCase):
    def setUp(self):
        self.keys = ["case/rust/128/random", "case/rust/128/local"]
        self.specs = [dict(name=k, binary="one", stdin=k) for k in self.keys]
        self.values = {k: dict(native=[ns] * 4, installed=[130] * 4, base=[130] * 4,
                               plus=[ns] * 4) for k, ns in zip(self.keys, (170, 100), strict=True)}
        self.native = {k: [[v["native"][0]] * 8 for _ in range(2)] for k, v in self.values.items()}

    def compare(self):
        return order.contrast(self.keys, self.values, self.native)

    def test_touching_intervals_and_tied_estimates(self):
        slow, fast = self.keys
        row = self.compare()
        self.assertEqual((row["faster"], row["slower"]), (fast, slow))
        for clients in row["forced"].values():
            self.assertEqual(clients, ["installed", "base"])
        self.values[slow]["native"][:] = [169] * 4
        self.assertTrue(all(not arms for arms in self.compare()["forced"].values()))
        self.values[slow]["native"][0] += 1
        self.assertEqual(self.compare()["forced"]["worker"], ["installed", "base"])

    def test_one_interleaved_prediction_or_noisy_control(self):
        slow, fast = self.keys
        self.values[slow]["base"][-1] += 1
        self.values[fast]["installed"][-1] -= 1
        self.assertEqual(self.compare()["forced"]["worker"], [])
        self.values[slow]["base"][-1] -= 1
        self.native[slow][1][-1] = 169
        row = self.compare()
        self.assertEqual(row["forced"], dict(worker=["base"], each_group=["base"], every_run=[]))
        self.assertEqual(row["group_ratios"], [1.7] * 5 + [679 / 400])
        self.native[slow][0][:4] = [100] * 4
        self.assertEqual(self.compare()["forced"], dict(worker=["base"], each_group=[], every_run=[]))

    def test_incomplete_or_invalid_observations(self):
        name = self.keys[0]
        for values in [self.values[name]["native"], self.values[name]["plus"], *self.native[name]]:
            for value in (True, 0, -1, 1.5):
                values[0] = value
                with self.assertRaisesRegex(Invalid, "invalid timing"):
                    self.compare()
            values.pop()
            with self.assertRaisesRegex(Invalid, "incomplete"):
                self.compare()
            values[0] = 1
            values.append(1)

    def test_pairs_must_match(self):
        for field, value in (("stdin", self.specs[0]["stdin"]), ("binary", "two")):
            specs = deepcopy(self.specs)
            specs[1][field] = value
            with self.assertRaisesRegex(Invalid, "different program or repeated input"):
                order.analyze(specs, self.values, self.native)
        with self.assertRaisesRegex(Invalid, "unmatched cases"):
            order.analyze(self.specs, self.values, {})

    def test_recorded_order_errors_remain_separate_from_votes(self):
        report = order.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        panels = report["panels"]
        self.assertEqual({k: v["pairs"] for k, v in panels.items()}, dict(keyslots=20, updates=32, operands=32))
        self.assertEqual(panels["keyslots"]["counts"]["worker"], dict(installed=0, base=0, plus=0))
        self.assertEqual(panels["updates"]["counts"]["worker"], dict(installed=2, base=3, plus=1))
        contrasts = panels["operands"]
        self.assertEqual(contrasts["counts"]["worker"], dict(installed=4, base=4, plus=4))
        self.assertEqual(contrasts["counts"]["each_group"], dict(installed=1, base=1, plus=1))
        self.assertEqual(contrasts["counts"]["every_run"], dict(installed=1, base=1, plus=1))
        for compiler in ("gcc", "rust"):
            for method in ("cartesian", "diagonal"):
                key = f"drift/{compiler}-{method}/1048576"
                row = contrasts["rows"][key]
                self.assertEqual((row["faster"], row["slower"]), (key + "/local", key + "/random"))
                self.assertEqual(row["forced"]["worker"], list(order.comparison.CLIENTS))
                self.assertGreater(min(row["group_ratios"]), 1)
        self.assertGreater(contrasts["rows"]["drift/rust-diagonal/1048576"]["minimum_ratio"], 1.87)
