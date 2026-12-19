"""Check the balanced four-way schedule without requiring a compiler."""
from collections import Counter
from unittest import TestCase, mock

from experiments.locality import solver_matrix as study


class SolverMatrix(TestCase):
    def test_fixed_seed_equal_answer_and_order_balance(self):
        first_inputs = {text for _, text, _ in study.pairs.registration()}
        rows = list(study.registration())
        self.assertEqual(study.model.fingerprint([s for s, _, _ in rows]), study.REGISTRATION)
        self.assertEqual((len(rows), len({s["case"] for s, _, _ in rows})), (96, 96))
        self.assertTrue(first_inputs.isdisjoint(text for _, text, _ in rows))
        for task, seed in study.SEEDS.items():
            orders = []
            for level, n in enumerate(study.pairs.SIZES[task]):
                group = [(s, text, output) for s, text, output in rows
                         if s["problem"] == task and s["level"] == level]
                self.assertEqual(len(group), 4)
                self.assertEqual({text for _, text, _ in group}, {study.pairs.stdin(task, n, seed)})
                self.assertEqual(len({out for _, _, out in group}), 1)
                self.assertEqual(len({s["binary_sha256"] for s, _, _ in group}), 4)
                orders.append([(s["language"], s["algorithm"]) for s, _, _ in group])
            for order in (*orders, *zip(*orders, strict=True)):
                self.assertCountEqual(order, study.PROGRAMS)
            steps = Counter((a, b) for order in orders for a, b in zip(order, order[1:]))
            self.assertEqual(steps, {(i, j): 1 for i in study.PROGRAMS for j in study.PROGRAMS if i != j})

    def test_effects_use_same_input_and_change_only_one_factor(self):
        groups = {}
        for spec, _, _ in study.registration():
            task, i, lang, algorithm = [spec[k] for k in ("problem", "level", "language", "algorithm")]
            ns = (5 ** i) * (2 if lang == "RUST2024" else 1) * (3 if algorithm == "B" else 1)
            groups[task, i, lang, algorithm] = dict(case=spec["case"], references=[ns] * 6, estimates=[ns] * 3)
        scores = study.contrasts(groups)
        for name, count, ratio in (("algorithms", 48, 3), ("toolchains", 48, 2), ("growth", 72, 5)):
            report = scores[name]
            self.assertEqual((report["n"], report["correct_stable"], report["within_factor_1_3"]), (count,) * 3)
            self.assertEqual({(r["native"], r["predicted"]) for r in report["details"]}, {(ratio, ratio)})

    def test_pooled_orders_use_separate_native_schedules(self):
        result = study.registered_scores()
        self.assertEqual(result["common_order"], dict(
            algorithms=dict(n=48, stable=42, correct_stable=41, within_factor_1_3=18),
            toolchains=dict(n=48, stable=21, correct_stable=19, within_factor_1_3=36),
            growth=dict(n=72, stable=66, correct_stable=66, within_factor_1_3=48)))
        report = result["repeatability"]
        self.assertEqual((report["inputs"], report["unanimous"], report["flips"]), (96, 338, 0))
        self.assertEqual(report["own_median_errors"], 2)
        expected = {"CPU 1": (24, 168, 1, 25, 98, 69, 51, 45), "CPU 3": (22, 170, 2, 28, 104, 64, 49, 48)}
        self.assertEqual(set(result["runs"]), set(expected))
        for name, run in result["runs"].items():
            self.assertEqual(run["authority"], "diagnostic_only")
            self.assertEqual(run["launches"], 1440)
            v = run["all"]["verdicts"]
            self.assertEqual((v["cells"], v["trials"]["n"]), (192, 576))
            votes = v["unanimous"]
            scaled = run["prior_local_scale"]["verdicts"]["unanimous"]
            self.assertEqual((v["split_cells"], votes["n"], votes["false_timeouts"],
                              run["all"]["timing"]["within_30pct"], votes["correct"], votes["missed_timeouts"],
                              scaled["n"] - scaled["correct"], run["scale_bounds"]["min_errors"]), expected[name])
            for n in (750_000, 1_600_000, 3_000_000, 5_000_000):
                case = f"kmer/{n}/RUST2024/A"
                comparison, = (p for p in run["algorithms"]["details"] if p["first"] == case)
                self.assertEqual(comparison["second"], case[:-1] + "B")
                self.assertTrue(comparison["stable"])
                self.assertLess(comparison["native"], 1)
                self.assertLess(comparison["predicted"], 1)
                self.assertEqual(comparison["within_factor_1_3"], name == "CPU 3" and n == 5_000_000)
            for key, first in (("algorithms", "lis/1700000/CPP20/A"),
                               ("toolchains", "merge/950001/CPP20/A")):
                pair, = (p for p in run[key]["details"] if p["first"] == first)
                self.assertTrue(pair["stable"])
                self.assertFalse(pair["correct_order"])
                self.assertGreater(pair["factor"], 1.8)

    def test_reject_crossed_hosts_or_another_study(self):
        with mock.patch.object(study, "read_capture", return_value={"meta": {"cpu": 3}}):
            with self.assertRaisesRegex(ValueError, "different solver CPU"):
                study.registered_scores()
        with self.assertRaises(ValueError):
            study.score(study.pairs.read_capture(study.pairs.ARCHIVE))

    def test_reject_one_response_reused_across_schedules(self):
        first, second = [study.read_capture(path) for _, path, _, _ in study.CAPTURES]
        # Both schedules have the same ordinary requests. Copy one complete
        # measurement, leaving the new schedule's native clocks intact.
        def metered(data):
            return next(t for t in data["rows"][0]["trials"] if t["arm"] == "metered")

        metered(second)["receipt"] = metered(first)["receipt"]
        with mock.patch.object(study, "read_capture", side_effect=[first, second]):
            with self.assertRaisesRegex(ValueError, "reused response across solver schedules"):
                study.registered_scores()
