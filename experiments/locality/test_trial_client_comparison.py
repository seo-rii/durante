"""Check which votes decide a limit and which repeats may change a submission."""
from unittest import TestCase

from . import device_votes as votes, trial_client_comparison as compare
from collect import Invalid


def cell(a, b=None, first=votes.AC):
    return {"cpu0": [first, a, a], "cpu2": [first, b or a, b or a]}


class ClientComparison(TestCase):
    def test_first_estimates_are_independent_and_only_strict_excess_times_out(self):
        limit = 8_000_000
        times = dict(installed=[limit] * 4, base=[limit, limit + 1, limit + 1, limit], plus=[limit + 1] * 4)
        report = compare.decisions([("test", 8, [cell(votes.TLE)], times)])
        first = report["first"]
        self.assertEqual([x["missed_timeouts"] for x in first["base"]], [1, 0])
        self.assertEqual([x["correct"] for x in first["native"]], [0, 0])
        self.assertEqual(report["correct_out_of_four"]["base"], [0, 0, 1, 0, 0])
        self.assertEqual(report["changes_to_plus"]["base"]["corrected"], [])
        self.assertEqual(report["changes_to_plus"]["installed"]["corrected"],
                         [dict(case="test", ms=8, native=votes.TLE)])
        reverse = compare.decisions([("other", 8, [cell(votes.AC)], times)])
        self.assertEqual(reverse["changes_to_plus"]["installed"]["regressed"],
                         [dict(case="other", ms=8, native=votes.AC)])
        with self.assertRaisesRegex(Invalid, "prediction"):
            compare.decisions([("test", 8, [cell(votes.AC)], dict(times, plus=[limit] * 3))])

    def test_split_votes_do_not_mask_another_inputs_unanimous_timeout(self):
        a, b, c = ("p/gcc-m/" + letter for letter in "abc")
        names = {a, b, c}
        native = {(a, 8): cell(votes.TLE, votes.AC), (b, 8): cell(votes.TLE), (c, 8): cell(votes.AC)}
        data = {a: [7_000_000] * 4, b: [9_000_000, 7_000_000] * 2, c: [7_000_000, 9_000_000] * 2}
        times = dict.fromkeys(names, 32_000_000)
        result = compare.summarize(names, times, dict.fromkeys(compare.CLIENTS, data), native)
        self.assertEqual(result["input_limits"]["excluded"], 1)
        self.assertEqual(result["submissions"]["excluded"], 0)
        self.assertEqual(result["submissions"]["correct_out_of_four"]["plus"], [0, 0, 0, 0, 1])
        self.assertEqual(result["timings"]["base"]["worst"], 8 / 7)
        native[b, 8] = cell(votes.AC)
        other = compare.summarize(names, times, dict.fromkeys(compare.CLIENTS, data), native)
        self.assertEqual(other["submissions"]["excluded"], 1)
        self.assertEqual(other["submissions"]["first"]["plus"][0]["n"], 0)

    def test_missing_measurements_and_wrong_denominators_fail_closed(self):
        name = "p/build/case"
        times = {name: 4_000_000}
        native = {(name, 1): cell(votes.AC)}
        for row in ([True] * 4, [0] * 4, [1] * 3, [1] * 5):
            with self.assertRaisesRegex(Invalid, "reading"):
                compare.summarize({name}, times, dict.fromkeys(compare.CLIENTS, {name: row}), native)
        with self.assertRaisesRegex(Invalid, "aligned"):
            compare.summarize({name}, times, dict.fromkeys(compare.CLIENTS, {}), {})
        with self.assertRaisesRegex(Invalid, "prediction"):
            compare.summarize({name}, times, dict.fromkeys(compare.CLIENTS, {}), native)
