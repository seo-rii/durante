"""Check which votes decide a limit and which repeats may change a submission."""
from unittest import TestCase

from . import device_votes as votes, trial_client_comparison as compare
from collect import Invalid


def cell(a, b=None, first=votes.AC):
    return {"cpu0": [first, a, a], "cpu2": [first, b or a, b or a]}


class ClientComparison(TestCase):
    def test_two_clocks_and_four_clients_match_the_original_comparison(self):
        a, b, c = "p/gcc/a", "p/gcc/b", "q/rust/c"
        names = {a, b, c}
        targets = dict.fromkeys(names, 32_000_000)
        native = {(a, 8): cell(votes.TLE, votes.AC), (b, 8): cell(votes.TLE), (c, 8): cell(votes.AC)}
        low, high = [8_000_000] * 4, [8_000_001] * 4
        public = {a: low, b: low, c: low}
        adjusted = {a: [7_000_000, 8_000_001] * 2, b: high, c: high}
        original = dict(installed=adjusted, base=public, plus=adjusted)
        expected = compare.summarize(names, targets, original, native)
        for readings, mapping in (
                (dict(public=public, adjusted=adjusted), {"public": "base", "adjusted": "plus"}),
                (dict(adjusted=adjusted, **original),
                 {"adjusted": "plus", "installed": "installed", "base": "base", "plus": "plus"})):
            clients = tuple(readings)
            result = compare.summarize(names, targets, readings, native, clients=clients, reference="adjusted")
            self.assertEqual(result["cases"], expected["cases"])
            self.assertEqual(result["timings"], {k: expected["timings"][v] for k, v in mapping.items()})
            for kind in ("input_limits", "submissions"):
                actual, old = result[kind], expected[kind]
                self.assertEqual(actual["excluded"], old["excluded"])
                for field in ("first", "correct_out_of_four", "stable_errors"):
                    keys = dict(mapping, native="native") if field == "first" else mapping
                    self.assertEqual(actual[field], {k: old[field][v] for k, v in keys.items()})
                self.assertNotIn("changes_to_plus", actual)
                changes = actual["changes_to_adjusted"]
                self.assertEqual(set(changes), set(clients) - {"adjusted"})
                self.assertEqual(len(old["changes_to_plus"]["base"]["corrected"]), 1)
                self.assertEqual(len(old["changes_to_plus"]["base"]["regressed"]), 1)
                for k, change in changes.items():
                    previous = old["changes_to_plus"].get(mapping[k], dict(corrected=[], regressed=[]))
                    self.assertEqual(change, previous)

    def test_client_names_reference_and_measurements_must_agree(self):
        name = "p/gcc/a"
        targets = {name: 4_000_000}
        split = cell(votes.TLE, votes.AC)
        native = {(name, 1): split}
        row = [1_000_000] * 4
        clients = ("public", "adjusted")
        peaks = dict.fromkeys(clients, row)
        for labels, reference, data in (
                (("public", "public", "adjusted"), "adjusted", peaks),
                (("adjusted",), "adjusted", {"adjusted": row}),
                (("native", "adjusted"), "adjusted", dict(native=row, adjusted=row)),
                (("", "adjusted"), "adjusted", {"": row, "adjusted": row}),
                (clients, "plus", peaks),
                (clients, "adjusted", {"public": row}),
                (clients, "adjusted", dict(peaks, other=row)),
                (clients, "adjusted", dict(peaks, public=row[:-1]))):
            with self.subTest(labels=labels, reference=reference, data=data):
                with self.assertRaises(Invalid):
                    compare.decisions([(name, 1, [split], data)], clients=labels, reference=reference)
                with self.assertRaises(Invalid):
                    readings = {k: {name: v} for k, v in data.items()}
                    compare.summarize({name}, targets, readings, native, clients=labels, reference=reference)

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

    def test_stable_errors_need_four_misses_and_count_distinct_problems(self):
        ms = 4
        times = dict(installed=[3_000_000] * 4, base=[5_000_000] * 4, plus=[3_000_000, 5_000_000] * 2)
        result = compare.decisions([
            ("p/gcc", ms, [cell(votes.TLE)], times),
            ("p/rust", ms, [cell(votes.TLE)], times),
            ("q/gcc", ms, [cell(votes.TLE)], times),
            ("p/other", ms, [cell(votes.AC)], times),
            ("r/gcc", ms, [cell(votes.TLE, votes.AC)], times),
        ])
        self.assertEqual(result["excluded"], 1)
        stable = result["stable_errors"]
        self.assertEqual(stable["installed"], dict(
            problems=2, missed_timeouts=3, false_timeouts=0,
            by_problem=dict(p=dict(missed_timeouts=2, false_timeouts=0),
                            q=dict(missed_timeouts=1, false_timeouts=0))))
        self.assertEqual(stable["base"]["by_problem"], {"p": dict(missed_timeouts=0, false_timeouts=1)})
        self.assertEqual(stable["plus"], dict(problems=0, missed_timeouts=0, false_timeouts=0, by_problem={}))
        for arm, row in stable.items():
            self.assertEqual(row["missed_timeouts"] + row["false_timeouts"], result["correct_out_of_four"][arm][0])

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
        data = dict.fromkeys(compare.CLIENTS, {name: [1_000_000] * 4})
        for target in (False, True, 0, -1, 4.0):
            with self.subTest(target=target), self.assertRaisesRegex(Invalid, "duration"):
                compare.summarize({name}, {name: target}, data, native)

    def test_every_limit_needs_three_valid_votes_from_each_worker_cpu(self):
        name = "p/build/case"
        data = dict.fromkeys(compare.CLIENTS, {name: [1_000_000] * 4})
        good = cell(votes.AC)
        for bad in ({"cpu0": good["cpu0"]}, dict(good, cpu3=good["cpu2"]),
                    dict(good, cpu0=good["cpu0"][:-1]), dict(good, cpu2=good["cpu2"] * 2),
                    cell("unknown"), cell(votes.TLE, first=None)):
            with self.subTest(bad=bad), self.assertRaisesRegex(Invalid, "votes"):
                compare.summarize({name}, {name: 4_000_000}, data, {(name, 1): bad})

    def test_deadlines_must_match_across_inputs_and_builds_of_one_problem(self):
        a, b, c, other = "p/gcc/a", "p/gcc/b", "p/rust/a", "q/gcc/a"
        names = {a, b, c, other}
        targets = dict.fromkeys(names, 4_000_000)
        data = dict.fromkeys(compare.CLIENTS, dict.fromkeys(names, [1_000_000] * 4))
        native = {(n, ms): cell(votes.AC) for n in names for ms in (1, 2)}
        del native[other, 2]
        self.assertEqual(compare.summarize(names, targets, data, native)["input_limits"]["first"]["plus"][0]["n"], 7)
        for name in (b, c):
            partial = native.copy()
            del partial[name, 2]
            with self.assertRaisesRegex(Invalid, "deadline grid"):
                compare.summarize(names, targets, data, partial)
            partial[name, 3] = cell(votes.AC)
            with self.assertRaisesRegex(Invalid, "deadline grid"):
                compare.summarize(names, targets, data, partial)
        for ms in (False, 0, -1, 1.5):
            with self.subTest(ms=ms), self.assertRaisesRegex(Invalid, "deadline"):
                compare.summarize(names, targets, data, {**native, (other, ms): cell(votes.AC)})
