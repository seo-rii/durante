"""Exact CPU ratio tests, including ties and inconsistent native clocks."""
from fractions import Fraction
from unittest import TestCase

from . import device_metrics as m
from collect import Invalid


def synthetic(scale=1, price=1, panel=m.device.STANDARD):
    result = []
    for spec in m.device.registered(panel):
        # A different exact factor for each axis. The second and third
        # estimates are deliberately useless for selecting a winner.
        ns = 5 ** spec["level"] * 3 ** spec["method"] * 7 ** spec["variant"]
        result.append(dict(case=spec["case"], spec=spec, work=1,
                           references=[ns * scale] * 6, estimates=[ns * price, 1, 1]))
    return result


def case(name, x, y, prediction):
    return dict(case=name, spec=dict(problem="p"), references=[x, y] * 3, estimates=[prediction], work=1)


class DeviceMetrics(TestCase):
    def test_one_variable_at_a_time_and_global_clock_cancellation(self):
        result = m.compare(synthetic(5, 11), synthetic(7, 13))
        for key, n, ratio in (("growth", 192, 5), ("distribution", 128, 7), ("algorithms", 128, 3)):
            total = result[key]["all"]
            self.assertEqual(total["n"], n)
            self.assertEqual(total["core_discrepancy"]["worst"], 1)
            self.assertEqual(total["durante"]["worse_of_two"]["within"]["110"], n)
            self.assertEqual(total["work"]["worse_of_two"]["within"]["200"], 0)
            for group in ("stable", "stable_125", "stable_200"):
                self.assertEqual(total[group]["durante"]["both"], n)
                self.assertEqual(total[group]["work"]["tie"], n)
                self.assertEqual(total[group]["work"]["both"], 0)
            for problem in result[key]["by_problem"].values():
                self.assertEqual(problem["n"], n // 8)
            for r in result[key]["details"]:
                for d in m.DIRECTIONS:
                    self.assertEqual(r[d]["native"], ratio)
                    self.assertEqual(r[d]["durante"], ratio)
        total = result["algorithms"]["all"]
        self.assertEqual(total["durante"]["regret"]["forward"]["worst"], 1)
        self.assertEqual(total["work"]["regret"]["reverse"]["median"], 3)

    def test_estimate_margin_is_inclusive_and_no_reference_selects_the_pairs(self):
        a, b = synthetic(), synthetic()
        for row in a + b:
            # Ignoring size, the prediction always favors method 1 by exactly 25%.
            row["estimates"][0] = 5 - row["spec"]["method"]
        groups = m.indexed(a, b)
        rows = [m.contrast(x, y) for x, y in m.neighbors(groups, m.AXES["algorithms"])]
        gaps = m.predicted_gaps(rows)
        self.assertEqual(gaps["125"], dict(n=128, correct=0))
        self.assertEqual(gaps["150"], dict(n=0, correct=0))
        rows[0]["reverse"]["durante"] = Fraction(5, 4)
        self.assertEqual(m.predicted_gaps(rows)["125"]["n"], 127)
        self.assertEqual(m.predicted_gaps(rows, ("forward",))["125"], dict(n=128, correct=0))
        self.assertEqual(m.predicted_gaps(rows, ("reverse",))["125"], dict(n=128, correct=1))

    def test_distribution_switch_requires_both_correct_winners(self):
        a, b = synthetic(), synthetic()
        for run in (a, b):
            for row in run:
                s = row["spec"]
                if s["variant"] and s["method"]:
                    row["references"] = [1] * 6
                    row["estimates"][0] = 1
        result = m.switches(m.indexed(a, b))
        self.assertEqual((result["n"], result["stable"], result["switches"]), (64, 64, 64))
        self.assertEqual(result["durante"]["forward"]["correct_switch"], 64)
        self.assertEqual(result["work"]["reverse"]["tie"], 64)
        for row in a:
            row["estimates"][0] = 1000 // row["estimates"][0]
        result = m.switches(m.indexed(a, b))
        self.assertEqual(result["durante"]["forward"]["inverted_switch"], 64)
        self.assertEqual(result["durante"]["reverse"]["correct_switch"], 64)

    def test_switch_tally_includes_missed_changes_and_the_same_wrong_winner(self):
        a, b = synthetic(), synthetic()
        for row in a + b:
            s = row["spec"]
            if s["method"] and s["variant"] and s["level"] < 2:
                row["references"] = [1] * 6
            row["estimates"][0] = 3 - s["method"]
        result = m.switches(m.indexed(a, b))
        for counts in result["durante"].values():
            self.assertEqual(sum(counts.values()), result["stable"])
            self.assertEqual(counts["missed_switch"], 32)
            self.assertEqual(counts["inverted_same"], 32)

    def test_exact_cutoffs_and_nearest_rank(self):
        n = 10**17
        values = [Fraction(13 * n + i, 10 * n) for i in range(-9, 11)]
        result = m.spread(values[::-1])
        self.assertEqual(result["within"], {"110": 0, "125": 0, "130": 10, "150": 20, "200": 20})
        self.assertEqual(m.spread(range(20, 0, -1))["p95"], 19)
        self.assertEqual(m.spread(range(21, 0, -1))["p95"], 20)
        self.assertEqual(m.factor(Fraction(3, 5), Fraction(1, 5)), 3)

    def test_stable_subsets_exact_odd_sums_and_ties(self):
        a = case("a", 1, 3, 1)
        b = case("b", 4, 5, 1)
        c = case("c", 2, 2, 3)
        first = m.contrast((a, c), (b, b))
        self.assertEqual(first["forward"]["native"], Fraction(9, 4))
        self.assertTrue(first["stable"])
        self.assertEqual(m.regret(first["forward"], "durante"), Fraction(9, 4))
        self.assertEqual(m.regret(first["reverse"], "durante"), Fraction(9, 4))
        # Exactly 1.25 on both cores. One estimate is wrong.
        d = case("d", 4, 4, 1)
        e = case("e", 5, 5, 2)
        edge = m.contrast((d, e), (e, d))
        self.assertTrue(edge["disagreement"])
        inverted = m.contrast((d, dict(d, estimates=[4])), (e, e))
        # A single shared native endpoint removes a comparison from stable.
        overlap = m.contrast((a, d), (b, b))
        result = m.summary([first, edge, inverted, overlap], choices=True)
        self.assertEqual((result["n"], result["disagree"], result["unresolved"]), (4, 1, 1))
        self.assertEqual(result["medians"]["n"], 3)
        self.assertEqual(result["stable_125"]["n"], 2)
        self.assertEqual(result["stable_200"]["n"], 1)
        self.assertEqual(result["stable_125"]["durante"],
                         dict(forward=1, reverse=0, both=0, tie=1, both_inverted=0))

    def test_first_run_labels_omit_both_first_native_trials(self):
        # The large first value would flip the reference if included in the median.
        a = dict(case("a", 1, 1, 4), references=[100, 3, 4, 4, 9, 9])
        b = dict(case("b", 1, 1, 5), references=[5] * 6)
        tied = dict(a, estimates=[5, 40])
        pairs = [((a, tied), (b, b)), ((a, b), (b, a)), ((a, b), (b, b))]
        data = m.first_runs([m.contrast(*p) for p in pairs], choices=True)
        self.assertEqual((data["n"], data["tied"], data["disagree"]), (3, 1, 1))
        self.assertEqual(data["agreed_125"], data["agreed"])
        self.assertEqual(data["agreed"]["n"], 1)
        self.assertEqual(data["agreed"]["cpu"]["both_inverted"], 1)
        self.assertEqual(data["agreed"]["durante"]["forward"], 1)
        self.assertEqual(data["agreed"]["durante"]["tie"], 1)
        self.assertEqual(data["cpu"]["worse_of_two"]["worst"], 25)
        self.assertEqual(data["durante"]["worse_of_two"]["n"], 3)
        self.assertEqual(data["durante"]["regret"]["worst"], 1.25)
        with self.assertRaisesRegex(Invalid, "missing held-out"):
            m.contrast((a, a), (b, dict(b, references=[5])))

    def test_relative_speed_thresholds_are_symmetric_and_include_exact_equality(self):
        almost = Fraction(2**62 - 1, 2**61)
        self.assertEqual(float(almost), 2)
        def row(actual, cpu, estimated):
            return {d: dict(native=a, cpu=b, durante=c)
                    for d, a, b, c in zip(m.DIRECTIONS, actual, cpu, estimated, strict=True)}

        half = Fraction(1, 2)
        rows = [
            row([2, 2], [2, 3], [half, 2]),
            row([half, half], [half, 1], [half, half]),
            row([almost, 1 / almost], [1, 1], [1, 2]),
            row([2, almost], [2, 2], [2, 2]),
        ]
        study = m.slowdowns(rows)
        self.assertEqual(study["200"], dict(
            slower=2, closer=1, unresolved=1,
            cpu=dict(detected=1, opposite_on_either_core=0, closer=1),
            durante=dict(detected=1, opposite_on_either_core=1, closer=0)))
        self.assertEqual(study["150"]["slower"], 3)
        self.assertEqual(study["400"]["cpu"]["closer"], 4)
        self.assertEqual(m.slowdowns([])["200"]["durante"]["detected"], 0)

    def test_toolchain_comparison_keeps_algorithm_and_input_unchanged(self):
        gcc = {d: synthetic(panel=m.device.LONG) for d in m.DIRECTIONS}
        clang = {d: synthetic(2, 3, m.device.CLANG) for d in m.DIRECTIONS}
        result = m.compilers(gcc, clang)
        self.assertEqual(result["all"]["stable_200"]["n"], 64)
        self.assertEqual(result["all"]["durante"]["reverse"]["median"], 1.5)
        for row in result["details"]:
            self.assertEqual(row["first"].removeprefix("gcc/"), row["second"].removeprefix("clang/"))
        for rows in clang.values():
            rows[0]["spec"]["output"] += 1
        with self.assertRaisesRegex(Invalid, "different inputs or reused"):
            m.compilers(gcc, clang)

    def test_mismatched_or_missing_programs_are_not_paired(self):
        a, b = synthetic(), synthetic()
        with self.assertRaisesRegex(Invalid, "unmatched device"):
            m.indexed(a, b[::-1])
        with self.assertRaisesRegex(Invalid, "duplicate CPU"):
            m.indexed(a + a[:1], b + b[:1])
        with self.assertRaisesRegex(Invalid, "incomplete"):
            m.indexed(a[1:], b[1:])
        for field in ("input_sha256", "expected_sha256", "binary_sha256"):
            bad = synthetic()
            bad[0]["spec"][field] = bad[1]["spec"][field] if field == "binary_sha256" else "changed"
            with self.assertRaisesRegex(Invalid, "unmatched algorithm"):
                m.compare(bad, bad)
