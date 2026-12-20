"""Exhaustive checks of the deadline bounds on small sets of submissions."""
from fractions import Fraction
from itertools import combinations_with_replacement, product
import unittest

from . import trial_deadline_conflicts as study
from .device_votes import AC, TLE
from collect import Invalid


MS = 1_000_000


def row(program, limit, native, *peaks):
    return dict(program=program, limit_ms=limit, native=native,
                peaks={"installed": list(peaks) if peaks else [limit * MS] * 4})


def exhaustive(rows, unanimous):
    """Score all four predictions directly, without reducing them to one peak."""
    settled = [r for r in rows if r["native"] is not None]
    wrong = any if unanimous else all

    def errors(convert):
        return sum(wrong((convert(ns) > r["limit_ms"] * MS) != (r["native"] == TLE)
                         for ns in r["peaks"]["installed"]) for r in settled)

    # Test every exact boundary, every open interval and both outer intervals.
    bounds = sorted({Fraction(r["limit_ms"] * MS, ns)
                     for r in settled for ns in r["peaks"]["installed"]})
    rates = [Fraction(1)]
    if bounds:
        rates.extend(bounds)
        rates.extend([bounds[0] / 2, bounds[-1] + 1])
        rates.extend((a + b) / 2 for a, b in zip(bounds, bounds[1:]))

    # One integer in each verdict interval represents all its possible outputs.
    inputs = sorted({ns for r in settled for ns in r["peaks"]["installed"]})
    outputs = sorted({1, *(r["limit_ms"] * MS + 1 for r in settled)})
    maps = (dict(zip(inputs, values, strict=True))
            for values in combinations_with_replacement(outputs, len(inputs)))
    return dict(settled=len(settled), excluded=len(rows) - len(settled),
                current_errors=errors(lambda ns: ns),
                rate_errors=min(errors(lambda ns: ns * rate) for rate in rates),
                monotone_errors=min(errors(mapping.__getitem__) for mapping in maps))


class DeadlineConflicts(unittest.TestCase):
    def check_bound(self, rows, unanimous):
        expected = exhaustive(rows, unanimous)
        result = study.bound(rows, "installed", unanimous=unanimous)
        self.assertEqual({k: result[k] for k in expected}, expected)

        observations = {(r["program"], r["limit_ms"]): r for r in rows}
        used = set()
        self.assertEqual(len(result["conflicts"]), expected["monotone_errors"])
        for pair in result["conflicts"]:
            self.assertEqual(set(pair), {"pass", "timeout"})
            for key, verdict in (("pass", AC), ("timeout", TLE)):
                witness = pair[key]
                identity = witness["program"], witness["limit_ms"]
                self.assertNotIn(identity, used)
                used.add(identity)
                original = observations[identity]
                self.assertEqual(original["native"], verdict)
                extreme = max if (verdict == AC) == unanimous else min
                self.assertEqual(witness["peak_ns"], extreme(original["peaks"]["installed"]))
            self.assertGreaterEqual(pair["pass"]["peak_ns"], pair["timeout"]["peak_ns"])
            self.assertLessEqual(pair["pass"]["limit_ms"], pair["timeout"]["limit_ms"])
        return result

    def test_all_small_vote_assignments(self):
        cases = [
            ("a/build", 1, (MS, MS + 1, MS - 1, MS)),
            ("a/build", 2, (MS, MS + 1, MS - 1, MS)),
            ("b/build", 1, (MS, MS, MS - 1, MS - 1)),
            ("c/build", 2, (2 * MS, 2 * MS + 1, MS + 1, 2 * MS)),
            ("d/build", 3, (2 * MS + 1, 2 * MS, 2 * MS, 2 * MS)),
        ]
        for votes in product((AC, TLE, None), repeat=len(cases)):
            rows = [row(name, limit, vote, *ns)
                    for (name, limit, ns), vote in zip(cases, votes, strict=True)]
            for unanimous in (False, True):
                with self.subTest(votes=votes, unanimous=unanimous):
                    self.check_bound(rows, unanimous)

    def test_equality_passes_and_one_more_nanosecond_times_out(self):
        readings = (MS + 1, MS, MS, MS + 1)
        rows = [row("a/build", 1, AC, *readings), row("b/build", 1, TLE, *readings)]
        self.assertEqual(study.bound(rows, "installed"), self.check_bound(rows, False))
        strict = self.check_bound(rows, True)
        self.assertEqual(strict["current_errors"], 2)
        self.assertEqual(strict["monotone_errors"], 1)

    def test_equal_rates_but_different_deadlines(self):
        rows = [row("a/build", 2, AC), row("b/build", 1, TLE)]
        result = self.check_bound(rows, False)
        self.assertEqual(result["rate_errors"], 1)
        self.assertEqual(result["monotone_errors"], 0)

    def test_one_ns_separates_two_rates_that_round_to_the_same_float(self):
        ns = 1 << 54
        rows = [row("a/build", 1, AC, *([ns] * 4)), row("b/build", 1, TLE, *([ns + 1] * 4))]
        self.assertEqual(self.check_bound(rows, True)["rate_errors"], 0)

    def test_two_disjoint_pairs_even_if_first_pass_conflicts_with_both_timeouts(self):
        rows = [row("a/build", 1, AC, *([4 * MS] * 4)), row("b/build", 2, AC),
                row("c/build", 2, TLE), row("d/build", 2, TLE, *([4 * MS] * 4))]
        for order in (rows, rows[::-1]):
            self.assertEqual(self.check_bound(order, False)["monotone_errors"], 2)

    def test_empty_and_unsettled_rows(self):
        self.check_bound([], False)
        self.check_bound([row("a/build", 1, None)], True)

    def test_select_only_the_requested_client(self):
        rows = [row("a/build", 1, AC)]
        rows[0]["peaks"]["plus"] = [MS + 1] * 4
        self.assertEqual(study.bound(rows, "installed")["current_errors"], 0)
        self.assertEqual(study.bound(rows, "plus")["current_errors"], 1)

    def test_duplicate_program_and_limit_even_when_unsettled(self):
        for vote in (AC, TLE, None):
            with self.subTest(vote=vote), self.assertRaises(Invalid):
                study.bound([row("a/build", 1, AC), row("a/build", 1, vote)], "installed")

    def test_malformed_rows(self):
        with self.assertRaisesRegex(Invalid, "deadline"):
            study.bound([None], "installed")
        valid = row("a/build", 1, AC)
        for field, invalid in (
            ("program", ("", None, 42)),
            ("limit_ms", (0, -1, True, 1.0, "2")),
            ("native", ("", "unknown", 0, False)),
            ("peaks", (None, {}, {"installed": []}, {"installed": [1] * 3},
                       {"installed": [1] * 5}, {"installed": "1234"})),
        ):
            for value in invalid:
                with self.subTest(field=field, value=value), self.assertRaises(Invalid):
                    study.bound([{**valid, field: value}], "installed")
            with self.subTest(missing=field), self.assertRaises(Invalid):
                study.bound([{k: v for k, v in valid.items() if k != field}], "installed")

    def test_bad_readings_even_in_excluded_rows(self):
        for ns, vote in product((0, -1, 1.0, True, "1", None), (AC, None)):
            with self.subTest(ns=ns, vote=vote), self.assertRaises(Invalid):
                study.bound([row("a/build", 1, vote, MS, MS, ns, MS)], "installed")

    def test_invalid_or_missing_client(self):
        for client in ("", " ", None, "other", 0):
            with self.subTest(client=client), self.assertRaises(Invalid):
                study.bound([row("a/build", 1, AC)], client)


if __name__ == "__main__":
    unittest.main()
