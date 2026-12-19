"""Compare two independent native vote sequences with individual ordinary measurements."""
from itertools import product
from unittest import TestCase

from . import device_votes as study

AC, TLE = study.AC, study.TLE


class DeviceVotes(TestCase):
    def test_all_binary_vote_patterns(self):
        rows = [dict(cpu2=list(v[:3]), cpu0=list(v[3:6]), predictions=list(v[6:]))
                for v in product((AC, TLE), repeat=12)]
        score = study.compare(rows)
        # Two of eight triples and two of 64 sextuples are unanimous.
        self.assertEqual(score["n"], 4096)
        self.assertEqual((score["cpu2_split"], score["cpu0_split"]), (3072, 3072))
        self.assertEqual((score["both_unanimous"], score["consensus"], score["conflict"]), (256, 128, 128))
        self.assertEqual(score["prediction_flips"], 3968)
        for name in ("cpu2", "cpu0", "forward", "reverse"):
            self.assertEqual(score["held_out"][name],
                             dict(n=512, correct=256, missed_timeouts=128, false_timeouts=128))
        for direction in ("forward", "reverse"):
            self.assertEqual(score[direction]["first"],
                             dict(all_agree=1024, cpu2_only=1024, cpu0_only=1024, device_only=1024))
            self.assertEqual(score[direction]["consensus"],
                             dict(n=128, correct=64, missed_timeouts=32, false_timeouts=32))

    def test_first_votes_disagree_with_majorities_on_split_rows(self):
        # The majority on each side is deliberately opposite to its first vote.
        row = dict(cpu2=[AC, TLE, TLE], cpu0=[TLE, AC, AC], predictions=[AC, TLE, TLE, TLE, AC, AC])
        score = study.compare([row])
        self.assertEqual((score["cpu2_split"], score["cpu0_split"]), (1, 1))
        self.assertEqual((score["consensus"], score["conflict"]), (0, 0))
        self.assertEqual(score["forward"]["first"]["cpu0_only"], 1)
        self.assertEqual(score["reverse"]["first"]["cpu2_only"], 1)
        self.assertEqual(score["forward"]["consensus"]["n"], 0)
        self.assertEqual(score["reverse"]["consensus"]["n"], 0)
        one = study.compare([dict(row, cpu0=[AC] * 3)])
        self.assertEqual((one["cpu2_split"], one["cpu0_split"], one["consensus"]), (1, 0, 0))
        self.assertEqual(one["forward"]["first"]["all_agree"], 1)
        self.assertEqual(one["reverse"]["first"]["device_only"], 1)

    def test_only_the_four_remaining_votes_decide_the_held_out_label(self):
        row = dict(cpu2=[AC, TLE, TLE], cpu0=[TLE] * 3, predictions=[TLE, AC, AC, AC, TLE, TLE])
        # A last-vote disagreement excludes only the second row.
        held = study.compare([row, dict(row, cpu0=[TLE, TLE, AC])])["held_out"]
        for name in ("cpu0", "forward"):
            self.assertEqual(held[name], dict(n=1, correct=1, missed_timeouts=0, false_timeouts=0))
        for name in ("cpu2", "reverse"):
            self.assertEqual(held[name], dict(n=1, correct=0, missed_timeouts=1, false_timeouts=0))

    def test_later_changes_count_once_without_replacing_the_first_decisions(self):
        rows = [
            dict(cpu2=[AC] * 3, cpu0=[AC] * 3, predictions=[TLE, AC, AC, TLE, AC, AC]),
            dict(cpu2=[TLE] * 3, cpu0=[TLE] * 3, predictions=[AC, TLE, TLE, TLE, AC, AC]),
            dict(cpu2=[AC] * 3, cpu0=[TLE] * 3, predictions=[TLE] * 6),
        ]
        score = study.compare(rows)
        self.assertEqual((score["consensus"], score["conflict"], score["prediction_flips"]), (2, 1, 2))
        self.assertEqual(score["forward"]["consensus"], dict(n=2, correct=0, missed_timeouts=1, false_timeouts=1))
        self.assertEqual(score["reverse"]["consensus"], dict(n=2, correct=1, missed_timeouts=0, false_timeouts=1))

    def test_reject_empty_or_incomplete_votes_and_unrecognized_results(self):
        with self.assertRaises(ValueError):
            study.compare([])
        row = dict(cpu2=[AC] * 3, cpu0=[TLE] * 3, predictions=[AC] * 6)
        for key, votes in row.items():
            for invalid in ([], votes[:-1], votes + [AC], votes[:-1] + ["Runtime Error"]):
                with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                    study.compare([row, row | {key: invalid}])


class BoundaryTests(TestCase):
    def test_extreme_agreed_limits_are_selected_without_the_first_trials(self):
        def votes(label, a, b, f, r):
            return dict(cpu2=[a, label, label], cpu0=[b, label, label], predictions=[f, AC, AC, r, AC, AC])

        split = votes(AC, AC, AC, AC, AC)
        split["cpu0"][-1] = TLE
        cells = {
            (0, 2): votes(TLE, TLE, TLE, TLE, TLE),
            (0, 4): votes(TLE, AC, TLE, TLE, AC),
            (0, 8): split,
            (0, 16): votes(AC, TLE, AC, AC, AC),
            (0, 32): votes(AC, AC, TLE, TLE, AC),
            (1, 4): votes(AC, AC, AC, AC, AC),
            (1, 8): votes(TLE, TLE, TLE, TLE, TLE),
            (2, 64): split,
            (3, 4): votes(TLE, TLE, TLE, TLE, TLE),
        }
        result = study.boundaries(cells)
        self.assertEqual(result["inputs"], 4)
        for k in ("bracketed", "crossed", "one_sided", "neither"):
            self.assertEqual(result[k], 1)
        self.assertEqual((result["timeout_only"], result["finish_only"]), (1, 0))
        self.assertEqual((result["timeout_at_max"], result["finish_at_min"]), (0, 0))
        held = result["held_out"]
        self.assertEqual(held["cpu2"], dict(both=0, missed_timeouts=1, false_timeouts=1, both_wrong=1))
        self.assertEqual(held["cpu0"]["both"], 1)
        self.assertEqual(held["forward"]["both"], 1)
        self.assertEqual(held["reverse"]["missed_timeouts"], 1)

    def test_one_sided_agreement_need_not_reach_the_registered_endpoint(self):
        def votes(label, *, split=False):
            other = AC if label == TLE else TLE
            return dict(cpu2=[other, label, label], cpu0=[other, label, other if split else label],
                        predictions=[other] * 6)

        cells = {
            (0, 256): votes(TLE),
            (1, 128): votes(TLE), (1, 256): votes(TLE, split=True),
            (2, 2): votes(AC),
            (3, 2): votes(AC, split=True), (3, 4): votes(AC),
            # Agreement at both endpoints in the wrong order belongs only to crossed.
            (4, 2): votes(AC), (4, 256): votes(TLE),
        }
        result = study.boundaries(cells)
        self.assertEqual((result["one_sided"], result["crossed"]), (4, 1))
        self.assertEqual((result["timeout_only"], result["finish_only"]), (2, 2))
        self.assertEqual((result["timeout_at_max"], result["finish_at_min"]), (1, 1))
        self.assertEqual(result["bracketed"], 0)


class SoleWinnerTests(TestCase):
    def test_opposite_later_votes_decide_even_if_first_trials_are_inverted(self):
        specs = [dict(case=str(k), input_sha256="same", method=k) for k in (0, 1)]
        cells = {}
        for ms in study.limits.LIMITS:
            cells[0, ms] = dict(cpu2=[AC, TLE, TLE], cpu0=[TLE] * 3)
            cells[1, ms] = dict(cpu2=[TLE, AC, AC], cpu0=[AC] * 3)
            if ms != 4:
                cells[1, ms]["cpu0"][2] = TLE
        schedules = {d: [dict(estimates=[x, 1, 1], work=x) for x in (4_000_001, 4_000_000)]
                     for d in ("forward", "reverse")}
        rows = study.holdout_pairs(specs, cells, schedules)
        row, = rows
        self.assertEqual(row["cases"], ["1", "0"])
        self.assertEqual(row["limit_ms"], 4)
        result = study.single_winners(rows)
        self.assertEqual(result["cpu2"]["inverted"], 1)
        self.assertEqual(result["cpu0"]["correct"], 1)
        self.assertEqual(result["forward"]["correct"], 1)
        self.assertEqual(result["reverse"]["correct"], 1)
        self.assertEqual(result["scale_ceiling"]["forward"], dict(ordered=1, maximum=1, monotone=1))

    def test_identical_case_names_across_compilers_and_multiple_limits(self):
        pair = [2_000_000, 10_000_000]
        base = dict(cases=["a", "b"], forward=pair, reverse=pair, forward_work=pair, reverse_work=pair,
                    cpu2=[AC, TLE], cpu0=[AC, TLE])
        rows = [dict(base, panel="gcc", limit_ms=2), dict(base, panel="gcc", limit_ms=4),
                dict(base, panel="gcc", limit_ms=8, cpu2=[TLE, TLE]),
                dict(base, panel="clang", limit_ms=4, cpu0=[TLE, AC])]
        result = study.single_winners(rows)
        self.assertEqual((result["n"], result["distinct_pairs"], result["repeated_pairs"]), (4, 2, 1))
        self.assertEqual(result["forward"]["all_limits_correct"], 2)
        for key in ("cpu0", "cpu2"):
            self.assertEqual((result[key]["correct"], result[key]["all_limits_correct"]), (3, 1))
        # Inconsistent labels for another limit still refer to one paired input.
        result = study.single_winners([*rows, dict(base, cases=["b", "a"], panel="gcc", limit_ms=16)])
        self.assertEqual((result["distinct_pairs"], result["forward"]["all_limits_correct"]), (2, 1))
        self.assertEqual(study.single_winners([])["distinct_pairs"], 0)

    def test_a_timeout_at_an_endpoint_cannot_double_count_a_tie(self):
        # (1/2, 1], (1, 2] and (1/2, 2] permit at most two simultaneous wins.
        pairs = [(1, 2, 1), (1, 2, 2), (1, 4, 2), (3, 3, 3), (4, 2, 3)]
        rows = [dict(cost=[x, y], limit_ms=ms) for x, y, ms in pairs]
        self.assertEqual(study.scale_ceiling(rows, "cost"), dict(ordered=3, maximum=2, monotone=3))
        self.assertEqual(study.scale_ceiling([], "cost"), dict(ordered=0, maximum=0, monotone=0))

    def test_scale_bound_matches_exhaustive_exact_deadlines(self):
        from fractions import Fraction
        from itertools import product

        for values in product((1, 2, 3), repeat=6):
            rows = [dict(limit_ms=i+1, cost=values[2*i:2*i+2]) for i in range(3)]
            ratios = {Fraction(r["limit_ms"], v) for r in rows for v in r["cost"]}
            best = max(sum(x * r["cost"][0] <= r["limit_ms"] < x * r["cost"][1] for r in rows)
                       for x in ratios)
            self.assertEqual(study.scale_ceiling(rows, "cost")["maximum"], best)
