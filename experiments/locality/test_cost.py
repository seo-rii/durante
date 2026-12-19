"""Check the paired native speed experiment independently of host speed."""
from collections import Counter
import copy
import gzip
import json
import unittest

from experiments.locality import cost


class SixOrders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(gzip.decompress((cost.HERE / "cost.json.gz").read_bytes()))

    def test_complete_orders(self):
        old_client = cost.default_model.read_model()["engine"]["client"]
        current = json.loads(gzip.decompress((cost.HERE / "revised-cost.json.gz").read_bytes()))
        for data, client, digest in (
            (self.data, old_client, "6464e19b5f00bf0df46a0813c618fca8280fed542060ff73949fbb1c131ca43f"),
            (current, cost.default_model.NEW_CLIENT, "43100f6572f9eb7aa6baa3ed743a5b304787275545013eb5643121bf0cf4fe76"),
        ):
            self.assertEqual(data["meta"]["identity"]["client"], client)
            self.assertEqual(cost.default_model.fingerprint(data), digest)
            report = cost.score(data)
            self.assertEqual({k: v["n"] for k, v in report.items()},
                             {"all": 40, "cpp": 36, "rust": 4, "single_thread": 38,
                              "under_10ms": 6, "10_to_under_100ms": 28, "at_least_100ms": 6})
            rows = data["rows"]
            self.assertEqual(len(rows), 720)
            counts = Counter((r["case"], r["arm"], i % 3) for i, r in enumerate(rows))
            self.assertEqual(len(counts), 40 * 3 * 3)
            self.assertEqual(set(counts.values()), {2})

    def test_reject_incomplete_or_reordered_results(self):
        for kind in ("missing", "settings", "timing", "order", "metered"):
            data = copy.deepcopy(self.data)
            rows = data["rows"]
            if kind == "missing":
                rows.pop()
            elif kind == "settings":
                data["meta"]["clock"] = False
            elif kind == "timing":
                rows[0]["cpu_ns"] = True
            elif kind == "order":
                rows[0], rows[1] = rows[1], rows[0]
            elif kind == "metered":
                rows[0]["instructions"] = 100
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                cost.score(data)

    def test_expanded(self):
        for name, clock, digest in (
            ("expanded-cost", True, "20ae520158ffa6dfd9dc4f92b4a10dcc9c34c2d28f53eeac4c6344dfca2e2077"),
            ("expanded-plain", False, "afe9c7c3fc62be6b3984d5290aea1cdebb783e51e2b9a287c0f17e2c5b66bf91"),
        ):
            data = json.loads(gzip.decompress((cost.HERE / (name + ".json.gz")).read_bytes()))
            self.assertEqual(cost.default_model.fingerprint(data), digest)
            self.assertEqual(data["meta"]["identity"]["client"], cost.default_model.NEW_CLIENT)
            self.assertIs(data["meta"]["clock"], clock)
            self.assertEqual(len(data["rows"]), 1440)
            report = cost.score(data)
            self.assertEqual({k: v["n"] for k, v in report.items()},
                             {"all": 80, "cpp": 40, "rust": 40, "single_thread": 80,
                              "under_10ms": 38, "10_to_under_100ms": 14, "at_least_100ms": 28})
            for arm in ("v14", "v15", "native"):
                whole = report["all"]["sum_case_medians_ms"][arm]
                parts = sum(report[k]["sum_case_medians_ms"][arm] for k in cost.DURATION_GROUPS)
                self.assertAlmostEqual(parts, whole, delta=.003)
            self.assertEqual(sum(report[k]["faster"] for k in cost.DURATION_GROUPS), report["all"]["faster"])
            # Check how the sensitivity range was computed. A speed ratio
            # on one shared machine is not itself a regression threshold.
            self.check_solver_range(data, report["all"])
            counts = Counter((r["case"], r["arm"], i % 3) for i, r in enumerate(data["rows"]))
            self.assertEqual(len(counts), 80 * 3 * 3)
            self.assertEqual(set(counts.values()), {2})

    def check_solver_range(self, data, stats):
        from statistics import median

        _, panel = cost.selected(cost.default_model.NEW_CLIENT, expanded=True)
        rows = data["rows"]
        cpu = {arm: {c["case"]: median(r["cpu_ns"] for r in rows if r["arm"] == arm and r["case"] == c["case"])
                     for c in panel} for arm in ("v14", "v15")}
        ratios = []
        for digest in {c["binary_sha256"] for c in panel}:
            cases = [c["case"] for c in panel if c["binary_sha256"] != digest]
            ratios.append(sum(cpu["v15"][c] for c in cases) / sum(cpu["v14"][c] for c in cases))
        self.assertEqual(stats["omit_solver_range"], [round(min(ratios), 4), round(max(ratios), 4)])

    def test_clock_order_balances_position_and_predecessor(self):
        orders = cost.schedule("both")
        positions = Counter((i, arm) for order in orders for i, arm in enumerate(order))
        adjacent = Counter(pair for order in orders for pair in zip(order, order[1:]))
        self.assertEqual(len(positions), 16)
        self.assertEqual(len(adjacent), 12)
        self.assertEqual(set(positions.values()), {1})
        self.assertEqual(set(adjacent.values()), {1})
        self.assertTrue(all(left != right for left, right in adjacent))

    def test_four_arm_crossover(self):
        data = json.loads(gzip.decompress((cost.HERE / "clock-cost.json.gz").read_bytes()))
        self.assertEqual(data["meta"]["identity"]["client"], cost.default_model.NEW_CLIENT)
        self.assertEqual(data["meta"]["clock"], "both")
        self.assertEqual(cost.default_model.fingerprint(data),
                         "95f999ae7f128b7da4df9d278fa4fd50880148e8bda415153c29d8e31eb1a97b")
        self.assertEqual(len(data["rows"]), 1280)
        report = cost.score(data)
        for key, size in (("all", 80), ("cpp", 40), ("rust", 40),
                          ("under_10ms", 38), ("10_to_under_100ms", 14), ("at_least_100ms", 28)):
            self.assertEqual(len(report[key]), 4)
            self.assertEqual({v["n"] for v in report[key].values()}, {size})
        positions = Counter()
        counters = {}
        for i, row in enumerate(data["rows"]):
            arm = (row["case"], row["arm"])
            positions[arm, row["clock"], i % 4] += 1
            readings = {k: row[k] for k in cost.score_native.BASE}
            if row["arm"] == "v15":
                readings.update(locality=row["locality"], activity=row["activity"], rep_locality=row["rep_locality"])
            # Four independent executions per clock setting, binary,
            # input and version. Rust startup may depend on the layout.
            self.assertEqual(counters.setdefault((arm, row["clock"]), readings), readings, arm)
        self.assertEqual(len(counters), 320)
        self.assertEqual(len(positions), 1280)
        self.assertEqual(set(positions.values()), {1})
        for language, arms in report["counter_comparison"].items():
            for arm, stats in arms.items():
                self.assertEqual(stats["repeatable"], 40)
                self.assertEqual(stats["same_rep"], 40)
                self.assertEqual(stats["same_across_clocks"], 40 if language == "CPP20" else 0)
                if language == "RUST2024":
                    self.assertLess(stats["instruction_difference"][2], 0)
                if arm == "v15":
                    self.assertGreaterEqual(stats["max_price_difference_pct"], stats["median_price_difference_pct"])
        # A varying counter inside a setting disqualifies that pair
        # from the live-minus-plain comparison.
        first = data["rows"][0]
        first["instructions"] += 1
        changed = cost.score(data)["counter_comparison"]
        self.assertEqual(sum(group[first["arm"]]["repeatable"] for group in changed.values()), 79)
        first["instructions"] -= 1
        data["rows"][0]["clock"] = not data["rows"][0]["clock"]
        with self.assertRaisesRegex(ValueError, "order"):
            cost.score(data)

    def test_clock_startup_prefixes_and_completed_suffixes(self):
        data = json.loads(gzip.decompress((cost.HERE / "clock-startup.json.gz").read_bytes()))
        self.assertEqual(cost.default_model.fingerprint(data),
                         "5b338c2d53f3eabe002e20b1dfde3f426295b75567d4216b01744413fdf479bf")
        identity, cases = cost.selected(cost.default_model.NEW_CLIENT, expanded=True)
        self.assertEqual(data["pipe_bytes"], 4096)
        self.assertEqual(data["identity"], identity)
        first = {}
        for case in cases:
            first.setdefault(case["binary_sha256"], case)
        self.assertEqual(len(data["rows"]), 40)
        for case in first.values():
            rows = [r for r in data["rows"] if r["case"] == case["case"]]
            self.assertEqual([(r["arm"], r["clock"]) for r in rows],
                             [(a, c) for a in ("v14", "v15") for c in (False, True)])
            self.assertEqual({r["language"] for r in rows}, {case["language"]})
            self.assertEqual(len({r["after"] for r in rows}), 1)
            self.assertTrue(all(r["after"] > 0 for r in rows))
            for plain, live in (rows[:2], rows[2:]):
                if case["language"] == "CPP20":
                    self.assertEqual(plain["before"], live["before"])
                else:
                    self.assertGreater(plain["before"], live["before"])
                    self.assertGreater(plain["mappings"], live["mappings"])

    def test_reject_mixed_profiles(self):
        for arm, field, value in (("native", "movs_bytes", 0),
                                  ("v14", "locality", {}),
                                  ("v15", "latency_bound", {}),
                                  ("v15", "instructions", 1),
                                  ("native", "wall_ns", 1 << 64)):
            data = copy.deepcopy(self.data)
            row = next(r for r in data["rows"] if r["arm"] == arm)
            row[field] = value
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                cost.score(data)

    def test_reject_unknown_experiments(self):
        for field, value in (("panel", "fresh"), ("clock", 1), ("cpu", True),
                             ("client_options", []), ("aslr_disabled", 1)):
            data = copy.deepcopy(self.data)
            data["meta"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                cost.score(data)

    def test_elapsed_and_cpu_are_separate(self):
        data = copy.deepcopy(self.data)
        for row in data["rows"]:
            row["wall_ns"] = {"native": 10, "v14": 20, "v15": 15}[row["arm"]]
            row["cpu_ns"] = {"native": 20, "v14": 30, "v15": 60}[row["arm"]]
        result = cost.score(data)["all"]
        self.assertEqual(result["omit_one_range"], [2., 2.])
        self.assertEqual(result["round_ratios"], [2.] * 6)
        self.assertEqual(result["v15_over_native"], 3.)
        self.assertEqual(result["elapsed"]["v15_over_native"], 1.5)
        self.assertEqual(result["elapsed"]["v15_over_v14"], .75)
        self.assertEqual(result["elapsed"]["faster"], 40)


if __name__ == "__main__":
    unittest.main()
