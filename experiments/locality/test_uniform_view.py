"""Verify the integer slider against all four aligned predictions at actual deadlines."""
import json
from unittest import TestCase
from unittest.mock import patch

from . import uniform_view as view
from .device_votes import AC, TLE
from collect import Invalid


def observation(name, ms, native, readings):
    return dict(program=name, limit_ms=ms, native=native,
                peaks={arm: list(readings) for arm in view.comparison.CLIENTS})


class Percentage(TestCase):
    def test_exact_boundary_is_a_pass_for_each_prediction(self):
        self.assertEqual(view.thresholds(4, [4_000_000] * 4), [100, 100])
        self.assertEqual(view.thresholds(4, [4_000_001] * 4), [99, 99])
        for ms in (2, 12, 24, 256):
            for values in ([1_000_000, 4_000_000, 4_000_001, 256_000_000],
                           [ms * 1_000_000 + delta for delta in (-1, 0, 1, 2)],
                           [2_050_137, 1_975_203, 1_975_203, 2_050_137]):
                first, last = view.thresholds(ms, values)
                for p in range(50, 301):
                    votes = [t * p > 100 * ms * 1_000_000 for t in values]
                    self.assertEqual(p > last, all(votes))
                    self.assertEqual(p > first, any(votes))
                    self.assertEqual(first < p <= last, any(votes) and not all(votes))

    def test_inexact_or_partial_inputs_are_rejected(self):
        for ms in (True, 2.0, 0, -2, 2**53):
            with self.assertRaises(Invalid):
                view.thresholds(ms, [1] * 4)
        for values in (None, [1] * 3, [1] * 5, [1, 2, 3, False], [0] * 4, [1.0] * 4):
            with self.assertRaises(Invalid):
                view.thresholds(2, values)

    def test_mixed_votes_are_excluded_and_a_shared_scale_cannot_reverse_two_peaks(self):
        rows = [observation("left/build", 32, TLE, [16_000_000] * 4),
                observation("right/build", 32, AC, [19_000_000] * 4),
                observation("left/build", 16, TLE, [15_000_000, 16_000_000, 16_000_001, 17_000_000]),
                observation("right/build", 16, None, [8_000_000] * 4)]
        result = view.population(rows)
        self.assertEqual(result["problems"]["right"]["mixed"], 1)
        self.assertEqual(len(result["problems"]["right"]["cells"]), 1)
        self.assertEqual(result["problems"]["left"]["cells"][1]["plus"], [94, 106])
        for bound in result["bounds"].values():
            self.assertEqual(bound, dict(settled=3, excluded=1, current_errors=1, rate_errors=1, monotone_errors=1))
        with self.assertRaisesRegex(Invalid, "duplicate"):
            view.population(rows + rows)
        for row in (observation("no-build", 4, AC, [1] * 4), observation("/build", 4, AC, [1] * 4)):
            with self.assertRaises(Invalid):
                view.population([row])

    def test_select_a_complete_shared_pair_before_opening_either_population(self):
        from . import trial_stride_history as history, trial_stride_pairs as current

        with patch.object(view.trial_update_history, "collect") as collect:
            with self.assertRaises(Invalid):
                view.payload(stride=1)
            with patch.object(history, "CLIENTS", view.previous.CLIENTS), self.assertRaises(Invalid):
                view.payload(stride=True)
            with patch.dict(current.PANELS, clear=True), self.assertRaises(Invalid):
                view.payload(stride=True)
            collect.assert_not_called()
        for selection in (False, True):
            with patch.object(view, "payload", return_value={"stride": selection}) as load:
                page = view.html(stride=selection)
                load.assert_called_once_with(stride=selection)
                self.assertIn("바이트 커서 추적", page)
                self.assertIn("설치판 직접 실행", page)

    def test_embedded_names_cannot_close_the_json_element(self):
        source = dict(name="</script><script>alert(1)</script>")
        with patch.object(view, "payload", return_value=source):
            page = view.html()
        self.assertNotIn(source["name"], page)
        self.assertEqual(json.loads(page.split('id="payload">', 1)[1].split("</script>", 1)[0]), source)
        self.assertNotIn("__PAYLOAD__", page)
        with patch.object(view, "payload", return_value=dict(ratio=float("nan"))), self.assertRaises(ValueError):
            view.html()


class CommonRate(TestCase):
    def test_a_tie_cannot_both_pass_and_time_out(self):
        a = observation("left/cpp", 4, AC, [4_000_000] * 4)
        b = observation("right/rust", 8, TLE, [8_000_000] * 4)
        c = observation("right/cpp", 2, TLE, [2_000_000] * 4)
        ignored = observation("mixed/cpp", 16, None, [2_000_000] * 4)
        self.assertEqual(view.common_rate([a, ignored], [b, c], "plus"),
                         dict(history_min=0, ready_min=0, ready_at_history_min=2, history_at_ready_min=1))

    def test_exact_ratio_between_ticks_and_beyond_the_slider(self):
        for ms in (2, 16):
            # Any multiplier in (limit / 1,999,999, limit / 1,999,998] works for both.
            a = observation("left/cpp", ms, AC, [2_000_001, 1_999_998, 3_000_000, 4_000_000])
            b = observation("right/rust", ms, TLE, [500_000, 1_999_999, 1_000_000, 200_000])
            self.assertEqual(view.common_rate([a], [b], "base"),
                             dict(history_min=0, ready_min=0, ready_at_history_min=0, history_at_ready_min=0))

    def test_every_optimal_interval_counts_even_when_they_are_disjoint(self):
        # The first server reaches one error at rates <= 1 or > 2.
        # The second reaches zero only above 3, so keeping only the first optimum fails.
        first = [observation("left/rust", 2, AC, [2_000_000] * 4),
                 observation("left/cpp", 4, TLE, [2_000_000] * 4)]
        second = [observation("right/cpp", 12, TLE, [4_000_000] * 4)]
        self.assertEqual(view.common_rate(first, second, "installed"),
                         dict(history_min=1, ready_min=0, ready_at_history_min=0, history_at_ready_min=1))


class CommonMonotone(TestCase):
    def test_equal_peaks_and_reversed_order_force_a_tradeoff(self):
        first = [observation("left/cpp", 4, AC, [5] * 4)]
        second = [observation("right/cpp", 4, TLE, [5] * 4),
                  observation("right/rust", 8, TLE, [3] * 4)]
        self.assertEqual(view.common_monotone(first, second, "plus"),
                         dict(history_min=0, ready_at_history_min=2, ready_min=0, history_at_ready_min=1,
                              history_missed_without_false=0, ready_missed_without_false=2))

    def test_shared_conversion_matches_every_small_nondecreasing_map(self):
        first = [observation("a/cpp", 4, AC, [4, 1, 2, 3]),
                 observation("a/cpp", 2, TLE, [4, 1, 2, 3]),
                 observation("b/cpp", 2, None, [4] * 4)]
        second = [observation("c/rust", 4, TLE, [1, 2, 3, 2]),
                  observation("d/rust", 8, AC, [3] * 4),
                  observation("e/rust", 8, TLE, [4] * 4)]
        second[0]["peaks"]["base"] = [1] * 4
        for history, ready in ((first, second), (second, first), (first, []), ([], second), ([], [])):
            for arm in ("base", "plus"):
                for unanimous in (False, True):
                    with self.subTest(history=len(history), ready=len(ready), arm=arm, unanimous=unanimous):
                        expected = self.enumerate_maps(history, ready, arm, any if unanimous else all)
                        self.assertEqual(view.common_monotone(history, ready, arm, unanimous=unanimous), expected)

    def enumerate_maps(self, history, ready, arm, wrong):
        from itertools import combinations_with_replacement

        # The three deadlines and a value above the last cover all possible verdicts.
        pairs, protected = [], []
        for times in combinations_with_replacement((2, 4, 8, 9), 4):
            errors = [0, 0]
            false_timeout = False
            for i, rows in enumerate((history, ready)):
                for row in rows:
                    if row["native"] is None:
                        continue
                    late = [times[p - 1] > row["limit_ms"] for p in row["peaks"][arm]]
                    if wrong(v != (row["native"] == TLE) for v in late):
                        errors[i] += 1
                        false_timeout |= row["native"] == AC
            pairs.append(tuple(errors))
            if not false_timeout:
                protected.append(tuple(errors))
        h, r_at_h = min(pairs)
        r, h_at_r = min((b, a) for a, b in pairs)
        missed = tuple(map(min, zip(*protected)))
        self.assertIn(missed, protected)
        return dict(history_min=h, ready_at_history_min=r_at_h, ready_min=r, history_at_ready_min=h_at_r,
                    history_missed_without_false=missed[0], ready_missed_without_false=missed[1])
