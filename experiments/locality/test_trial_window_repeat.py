"""Check the repeated worker votes and CPU times against the registered schedule."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import trial_submissions, trial_window_repeat as study, trial_window_results as results
from .device_votes import AC, TLE
from collect import Invalid


X, Y = "p/build/x", "p/build/y"
LIMIT = 2
CONTROL = 16
NS = LIMIT * 1_000_000


def receipts(x=AC, y=AC):
    """The baseline deliberately disagrees with the two later votes on each CPU."""
    votes, controls = {}, {}
    for name, status in ((X, x), (Y, y)):
        baseline = TLE if status == AC else AC
        votes[name, LIMIT] = {cpu: [baseline, status, status] for cpu in ("cpu0", "cpu2")}
        votes[name, CONTROL] = {cpu: [AC] * 3 for cpu in ("cpu0", "cpu2")}
        controls[name] = [NS + (status == TLE)] * 4
    return votes, controls


def reference(votes):
    return trial_submissions.reference([votes[X, LIMIT], votes[Y, LIMIT]])


class PooledVotes(TestCase):
    def test_align_by_case_and_limit_keep_first_baseline_and_preserve_both_runs(self):
        first = receipts()
        second = tuple(dict(reversed(d.items())) for d in receipts(TLE, AC))
        first[0][X, LIMIT] = {"cpu0": [AC, TLE, AC], "cpu2": [TLE, AC, TLE]}
        second[0][X, LIMIT] = {"cpu0": [TLE, AC, AC], "cpu2": [AC, TLE, TLE]}
        first[1][X] = [11, 12, 13, 14]
        second[1][X] = [21, 22, None, 24]
        second[0][X, CONTROL]["cpu2"][1] = TLE
        before = deepcopy((first, second))

        votes, controls = study.combine(first, second)

        self.assertEqual((first, second), before)
        self.assertEqual(votes.keys(), first[0].keys())
        self.assertEqual(votes[X, LIMIT], {"cpu0": [AC, TLE, AC, AC, AC],
                                           "cpu2": [TLE, AC, TLE, TLE, TLE]})
        self.assertEqual(votes[X, CONTROL]["cpu2"], [AC, AC, AC, TLE, AC])
        self.assertEqual(controls, {X: [11, 12, 13, 14, 21, 22, None, 24], Y: [NS] * 8})

    def test_timeouts_on_different_inputs_do_not_settle_a_submission(self):
        first, second = receipts(TLE, AC), receipts(AC, TLE)
        self.assertEqual(reference(first[0]), TLE)
        self.assertEqual(reference(second[0]), TLE)
        votes, controls = study.combine(first, second)
        self.assertIsNone(reference(votes))
        self.assertIsNone(results.classify(list(controls.values()), LIMIT, runs=2))

    def test_same_input_settles_timeout_even_when_another_input_splits(self):
        votes, controls = study.combine(receipts(TLE, AC), receipts(TLE, TLE))
        self.assertEqual(reference(votes), TLE)
        self.assertEqual(results.classify(list(controls.values()), LIMIT, runs=2), TLE)

    def test_all_passes_despite_first_timeouts_on_both_cpus_in_both_runs(self):
        votes, controls = study.combine(receipts(), receipts())
        self.assertEqual(reference(votes), AC)
        self.assertEqual(results.classify(list(controls.values()), LIMIT, runs=2), AC)

    def test_each_of_eight_held_out_votes_matters(self):
        for status, opposite in ((AC, TLE), (TLE, AC)):
            for run in (0, 1):
                for cpu in ("cpu0", "cpu2"):
                    for repeat in (1, 2):
                        with self.subTest(status=status, run=run, cpu=cpu, repeat=repeat):
                            pair = receipts(status), receipts(status)
                            pair[run][0][X, LIMIT][cpu][repeat] = opposite
                            votes, _ = study.combine(*pair)
                            self.assertIsNone(reference(votes))

    def test_different_deadlines_even_with_equal_request_counts(self):
        first, second = receipts(), receipts()
        second[0][X, LIMIT + 1] = second[0].pop((X, LIMIT))
        with self.assertRaises(Invalid):
            study.combine(first, second)

    def test_equal_floats_are_not_integer_milliseconds_in_either_run(self):
        for index in (0, 1):
            pair = receipts(), receipts()
            votes = pair[index][0]
            votes[X, float(LIMIT)] = votes.pop((X, LIMIT))
            with self.assertRaisesRegex(Invalid, "invalid repeat request"):
                study.combine(*pair)

    def test_missing_or_extra_control_even_if_both_runs_agree(self):
        for changed in ((0,), (1,), (0, 1)):
            for extra in (False, True):
                with self.subTest(changed=changed, extra=extra), self.assertRaises(Invalid):
                    pair = receipts(), receipts()
                    for run in changed:
                        if extra:
                            pair[run][1]["p/build/z"] = [NS] * 4
                        else:
                            del pair[run][1][Y]
                    study.combine(*pair)

    def test_require_both_registered_cpus_and_exactly_three_valid_votes(self):
        for run in (0, 1):
            for bad in ({"cpu0": [AC] * 3},
                        {"cpu0": [AC] * 3, "cpu2": [AC] * 3, "cpu3": [AC] * 3},
                        {"cpu0": [AC] * 2, "cpu2": [AC] * 3},
                        {"cpu0": [AC] * 3, "cpu2": [AC] * 4},
                        {"cpu0": [None, AC, AC], "cpu2": [AC] * 3},
                        {"cpu0": [AC] * 3, "cpu2": [AC, TLE, "wrong answer"]}):
                with self.subTest(run=run, bad=bad), self.assertRaises(Invalid):
                    pair = receipts(), receipts()
                    pair[run][0][X, LIMIT] = bad
                    study.combine(*pair)

    def test_validate_each_controls_list_before_joining(self):
        for run in (0, 1):
            for bad in ([NS] * 3, [NS] * 5, [NS, 0, NS, NS], [NS, NS, -1, NS],
                        [True, NS, NS, NS], [NS, NS, NS, 1.0], [NS, "1", NS, NS]):
                with self.subTest(run=run, bad=bad), self.assertRaises(Invalid):
                    pair = receipts(), receipts()
                    pair[run][1][X] = bad
                    study.combine(*pair)
        first, second = receipts(), receipts()
        first[1][X], second[1][X] = [NS] * 3, [NS] * 5
        with self.assertRaises(Invalid):
            study.combine(first, second)


class PooledControls(TestCase):
    def test_averages_instead_of_summing_both_passes(self):
        a = {X: [NS] * 4, Y: [NS] * 4}
        b = {X: [NS] * 4 + [3 * NS] * 4, Y: [NS] * 7 + [None]}
        drift = results.drift(a.keys(), a, b, runs=2)
        self.assertEqual((drift["inputs"], drift["censored"], drift["median_ratio"]), (2, 1, 2.0))
        for runs in (True, 3, 0):
            with self.subTest(runs=runs), self.assertRaises(Invalid):
                results.drift(a.keys(), a, b, runs=runs)

    def test_repeated_response_cannot_supply_both_runs(self):
        from .test_trial_window_results import capture, panel

        _, specs, _, _ = panel()
        captures = [capture(cpu, specs) for cpu in (0, 2)]
        with patch.object(results.trial_limits, "read", side_effect=lambda cpu, batch: {"meta": {"cpu": cpu}}), \
             patch.object(results, "read", side_effect=captures), \
             patch.object(study, "read", side_effect=deepcopy(captures)):
            with self.assertRaisesRegex(Invalid, "reused"):
                study.measurements(specs)

    def test_target_transitions_keep_mixed_decisions(self):
        first = {X: dict(result="confirmed"), Y: dict(result="mixed")}
        second = {X: dict(result="mixed"), Y: dict(result="refuted")}
        table = study.transitions(first, second)
        self.assertEqual(table["confirmed"], {"confirmed": 0, "refuted": 0, "mixed": 1})
        self.assertEqual(table["mixed"]["refuted"], 1)
        self.assertEqual(sum(sum(d.values()) for d in table.values()), 2)
        with self.assertRaises(Invalid):
            study.transitions(first, {X: second[X]})
        with self.assertRaises(Invalid):
            study.transitions(first, {X: second[X], Y: dict(result="invalid")})

    def test_censored_time_cannot_decide_but_another_complete_timeout_can(self):
        for value in (NS, NS + 1):
            censored = [value] * 7 + [None]
            self.assertIsNone(results.classify([censored], LIMIT, runs=2))
            self.assertEqual(results.classify([censored, [NS + 1] * 8], LIMIT, runs=2), TLE)

    def test_equality_passes_and_one_nanosecond_over_splits_the_row(self):
        self.assertEqual(results.classify([[NS] * 4], LIMIT), AC)
        self.assertEqual(results.classify([[NS] * 8], LIMIT, runs=2), AC)
        self.assertIsNone(results.classify([[NS] * 7 + [NS + 1]], LIMIT, runs=2))
        self.assertIsNone(results.classify([[NS] + [NS + 1] * 7], LIMIT, runs=2))

    def test_exact_width_for_every_input(self):
        with self.assertRaises(Invalid):
            results.classify([[NS] * 8], LIMIT)
        for size in (4, 7, 9):
            with self.subTest(size=size), self.assertRaises(Invalid):
                results.classify([[NS + 1] * 8, [NS] * size], LIMIT, runs=2)


class RepeatArchive(TestCase):
    def test_each_cpu_requires_its_own_repeat_archive(self):
        for cpu in (True, 0.0, 1, 3):
            with self.assertRaisesRegex(Invalid, "CPU"):
                study.read(cpu)
        self.assertEqual(set(study.PINS), {0, 2})
        self.assertTrue(set(study.PINS.values()).isdisjoint(results.PINS.values()))
        with patch.object(study, "PINS", results.PINS), self.assertRaisesRegex(Invalid, "archive"):
            study.read(0)

    def test_pooled_verdict_never_overrides_a_disagreement(self):
        report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["native_launches"], 53_136)
        self.assertEqual(report["pooled_baseline"], "first")
        a, b, both = (report[k] for k in ("first", "repeat", "pooled"))
        self.assertEqual(a["matched"], dict(confirmed=76, refuted=20, mixed=14))
        self.assertEqual(b["matched"], dict(confirmed=75, refuted=18, mixed=17))
        self.assertEqual(both["matched"], dict(confirmed=69, refuted=14, mixed=27))
        self.assertEqual(both["by_direction"], dict(missed_timeouts=dict(confirmed=63, refuted=2, mixed=9),
                                                      false_timeouts=dict(confirmed=6, refuted=12, mixed=18)))
        self.assertEqual(both["predictions"]["others"]["correct_out_of_four"]["installed"], [42, 0, 0, 0, 233])
        self.assertEqual(both["predictions"]["others"]["excluded"], 35)
        self.assertEqual(both["predictions"]["controls"]["correct_out_of_four"]["installed"], [0, 0, 0, 0, 192])
        self.assertEqual(report["control_change"]["inputs"], 1408)
        self.assertEqual(report["control_change"]["censored"], 0)
        self.assertEqual(report["bounds"]["installed"]["all_wrong"]["current_errors"], 111)
        reversed_programs = {key for key, t in a["targets"].items()
                             if {t["native"], b["targets"][key]["native"]} == {AC, TLE}}
        self.assertEqual(reversed_programs, {"merges/rust-heap", "sensors/gcc-series"})
        for r in (a, b, both):
            self.assertEqual(len(r["targets"]), 110)
            self.assertEqual(len(r["decisions"]), 612)
        for first, second, pooled in zip(a["decisions"], b["decisions"], both["decisions"], strict=True):
            for key in ("program", "role", "limit_ms", "peaks"):
                self.assertEqual(first[key], second[key])
                self.assertEqual(first[key], pooled[key])
            self.assertEqual(pooled["first"], first["first"])
            if pooled["native"] is not None:
                self.assertEqual(pooled["native"], first["native"])
                self.assertEqual(pooled["native"], second["native"])
        for state, counts in report["transitions"].items():
            self.assertEqual(sum(counts.values()), a["matched"][state])
            self.assertEqual(sum(row[state] for row in report["transitions"].values()), b["matched"][state])
