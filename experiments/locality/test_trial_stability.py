"""No averaging, best-of-four choices or replacement of incomplete measurements."""
from copy import deepcopy
from unittest import TestCase

from . import trial_stability as study
from collect import Invalid


def fixture():
    specs = [dict(problem="p", label=key) for key in ("left", "right")]
    native = {("p", "left"): [[900, 99, 100], [1, 100, 97]],
              ("p", "right"): [[1, 125, 127], [1, 125, 126]]}
    values = {"left": [100, 101, 100, 101], "right": [106, 105, 107, 108]}

    def timings():
        return {key: [dict(estimates=pair, case=key, spec=dict(problem="p")) for pair in (v[:2], v[2:])]
                for key, v in values.items()}

    arms = {key: dict(timings=timings()) for key in ("base", "plus")}
    return specs, {"p": dict(arms=arms)}, native


class Stability(TestCase):
    def test_every_integer_deadline_matches_explicit_verdict_changes(self):
        # AC exactly on a deadline, TLE one ns later. Count each case
        # only once even when several integer limits split the runs.
        for low, high in ((1, 1), (1, 1_000_000), (1_000_000, 1_000_001),
                          (1_000_001, 1_999_999), (1_010_000, 3_990_000),
                          (990_000, 1_010_000), (950_000, 1_050_000),
                          (950_001, 1_049_999), (999_999, 1_050_000), (1, 11_000_000)):
            limits = [ms * 1_000_000 for ms in range(1, 13) if low <= ms * 1_000_000 < high]
            actual = study.limit_changes([(low, high)])
            self.assertEqual(actual["affected"], bool(limits))
            self.assertEqual(actual["case_limits"], len(limits))
            for pct in (1, 5):
                pass_gap = {ns for ns in limits if 100 * (ns - low) >= ns * pct}
                fail_gap = {ns for ns in limits if 100 * (high - ns) >= ns * pct}
                self.assertEqual(actual[f"either_{pct}pct"], bool(pass_gap | fail_gap))
                self.assertEqual(actual[f"both_{pct}pct"], bool(pass_gap & fail_gap))

    def test_integer_limits_do_not_round_large_observations(self):
        # The ceiling remains exact even where adjacent ns would
        # round to the same double. Never enumerate the full interval.
        last = 18_446_744_073_709
        edge = last * 1_000_000
        actual = study.limit_changes([(1, edge), (edge, edge + 1), (edge - 1, edge)])
        self.assertEqual(actual, dict(cases=3, affected=2, case_limits=last,
                                     either_1pct=1, either_5pct=1, both_1pct=1, both_5pct=1))
        for bad in ((1, 0), (2, 1), (-1, 2), (True, 1), (1, 1.5)):
            with self.assertRaises(Invalid):
                study.limit_changes([bad])

    def test_installed_bounds_use_their_own_four_reports(self):
        _, panels, native = fixture()
        arms = panels["p"]["arms"]
        arms["installed"] = deepcopy(arms["plus"])
        arms["installed"]["timings"]["right"][0]["estimates"] = [1, 2_000_000]
        spans = study.bounds(panels, native, arms=("plus", "installed"))
        result = study.deadlines(spans, ("worker", "plus", "installed"))
        self.assertEqual(result["installed"]["affected"], 1)
        self.assertEqual(result["plus"]["affected"], 0)
        self.assertEqual(result["worker"]["affected"], 0)
        self.assertEqual(study.deadlines({}, ("plus",))["plus"]["cases"], 0)

    def test_later_worker_readings_and_an_inclusive_margin(self):
        specs, panels, native = fixture()
        rows = study.bounds(panels, native)
        result = study.summarize(specs, rows)
        self.assertEqual(rows["p", "left"]["worker"], (97, 100))
        self.assertEqual(result["worker"]["clear"], 1)
        self.assertEqual(result["plus"], dict(cases=2, identical=0, within_1pct=1, within_5pct=2,
                                              pairs=1, disjoint=1, matched=1, reversed=0,
                                              clear=1, matched_clear=1))
        rows["p", "right"]["worker"] = (124, 127)
        self.assertEqual(study.summarize(specs, rows)["plus"]["matched_clear"], 0)

    def test_overlapping_ranges_even_on_a_single_touch(self):
        specs, panels, native = fixture()
        readings = panels["p"]["arms"]["plus"]["timings"]
        readings["left"][1]["estimates"][1] = 105
        result = study.summarize(specs, study.bounds(panels, native))
        self.assertEqual(result["base"]["matched"], 1)
        self.assertEqual(result["plus"]["within_5pct"], 2)
        for field in ("matched", "reversed", "matched_clear", "disjoint"):
            self.assertEqual(result["plus"][field], 0)

    def test_reversal_is_distinct_from_unresolved_native_order(self):
        specs, panels, native = fixture()
        rows = study.bounds(panels, native)
        rows["p", "right"]["plus"] = (80, 80)
        result = study.summarize(specs, rows)
        self.assertEqual(result["plus"]["reversed"], 1)
        self.assertEqual(result["plus"]["identical"], 1)
        rows["p", "right"]["worker"] = (98, 126)
        result = study.summarize(specs, rows)
        self.assertEqual(result["worker"]["disjoint"], 0)
        self.assertEqual(result["plus"]["reversed"], 0)
        self.assertEqual(result["plus"]["disjoint"], 1)
        self.assertEqual(result["base"]["matched"], 0)

    def test_one_censored_method_does_not_hide_the_other_time_range(self):
        specs, panels, native = fixture()
        del native["p", "left"]
        result = study.summarize(specs, study.bounds(panels, native))
        self.assertEqual(result["plus"]["cases"], 1)
        self.assertEqual(result["plus"]["pairs"], 0)

    def test_incomplete_or_duplicate_input(self):
        specs, panels, native = fixture()
        for bad in ([], [1], [0, 1], [True, 1]):
            broken = deepcopy(panels)
            broken["p"]["arms"]["plus"]["timings"]["left"][0]["estimates"] = bad
            with self.assertRaises(Invalid):
                study.bounds(broken, native)
        with self.assertRaisesRegex(Invalid, "registered"):
            study.summarize(specs + specs, study.bounds(panels, native))
        native["p", "left"][1].pop()
        with self.assertRaisesRegex(Invalid, "native"):
            study.bounds(panels, native)
