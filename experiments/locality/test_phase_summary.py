"""Keep individual votes, instrumented CPU costs and estimates separate."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase

from . import phase_summary as summary
from collect import Invalid


def fixture():
    def reading(a, b):
        return dict(estimates=[a, b], first=dict(cpu_ns=99), references=[1, 4, 5, 6])

    def arm(cost):
        return dict(cpu_ns=cost, timings={"item": [reading(100, 100), reading(101, 100)]})

    return {"one": dict(arms=dict(base=arm(800), plus=arm(880)))}


class DeviceSummary(TestCase):
    def test_one_percent_is_inclusive_across_cores(self):
        data = fixture()
        repeat = summary.agreement(data)["plus"]
        self.assertEqual((repeat["n"], repeat["equal"], repeat["within_one_percent"]), (1, 0, 1))
        data["one"]["arms"]["plus"]["timings"]["item"][1]["estimates"][0] = 102
        self.assertEqual(summary.agreement(data)["plus"]["within_one_percent"], 0)
        data["one"]["arms"]["base"]["timings"]["item"][0]["estimates"].pop()
        with self.assertRaises(Invalid):
            summary.agreement(data)

    def test_both_meter_passes_vs_identical_native_mix(self):
        data = fixture()
        cost = summary.acquisition_cost(data)
        self.assertEqual(cost["native_total_x2_ns"], 18)
        self.assertEqual(cost["base"]["first_over_native"], 22)
        self.assertEqual(cost["plus"]["mean_over_native"], 880 / 18)
        self.assertEqual(cost["plus_over_base"], 1.1)
        data["one"]["arms"]["base"]["timings"]["item"][0]["references"][2] = 7
        with self.assertRaises(Invalid):
            summary.acquisition_cost(data)

    def test_reject_a_duplicate_vote_or_another_candidate(self):
        batch = summary.limits.EXTENSION
        run = dict(candidate=summary.trial.BALANCED, panels={k: {} for k in batch.studies})
        with self.assertRaises(Invalid):
            summary.worker_score([(batch, run)])
        run["candidate"] = summary.trial.PHASE
        with self.assertRaisesRegex(Invalid, "repeated"):
            summary.worker_score([(batch, run), (batch, deepcopy(run))])

    def test_reference_distance_uses_both_cores_and_exact_edges(self):
        def band(a, b):
            rows = [dict(cpu=cpu, target_x2=ns) for cpu, ns in zip((0, 2), (a, b), strict=True)]
            return summary.gap_band(rows, 4)

        for pair, expected in (((4_000_000, 1), "200"), ((1, 4_000_001), "150"),
                               ((6_400_000, 1), "125"), ((1, 6_400_001), "near"),
                               ((10_000_000, 12_000_000), "125"),
                               ((16_000_000, 12_000_000), "150"),
                               ((16_000_000, 20_000_000), "200"),
                               ((2_000_000, 16_000_000), "near")):
            self.assertEqual(band(*pair), expected)
        with self.assertRaises(Invalid):
            band(0, 1)

    def test_deadline_margin_excludes_reference_limit_and_censored_rows(self):
        cases = [dict(problem="p", label=label) for label in ("a", "b")]
        ac, tle = summary.limits.votes.AC, summary.limits.votes.TLE
        rows = {("p", "a"): [dict(cpu=c, target_x2=2_000_000, timer=1, base=2_000_000,
                                    plus=2_000_000 + c) for c in (0, 2)]}
        ok = dict(cpu0=[ac, ac, ac], cpu2=[tle, ac, ac])
        cells = {(0, 2): ok, (1, 2): ok, (0, 256): ok,
                 (0, 4): dict(cpu0=[ac, tle, ac], cpu2=[ac, ac, ac]),
                 (0, 8): dict(cpu0=[ac, tle, tle], cpu2=[tle, tle, tle])}
        result = summary.margins(cases, cells, rows)
        band = result["200"]
        self.assertEqual((band["n"], band["timeout"], band["split"]), (2, 1, 1))
        # Equality passes. A single wrong core loses the comparison.
        self.assertEqual(band["base"], dict(correct=1, false_timeouts=0, missed_timeouts=1))
        self.assertEqual(band["plus"], dict(correct=0, false_timeouts=1, missed_timeouts=1))
        self.assertEqual(band["worker"], band["plus"])
        self.assertEqual(sum(r["n"] for r in result.values()), 2)

    def test_the_arithmetic_client_on_old_and_new_cpu_cases(self):
        result = summary.score(summary.phase_replay.ARITHMETIC)
        self.assertEqual(result["candidate"], summary.trial.ARITHMETIC)
        self.assertEqual(result["direct"]["arithmetic"]["repeat"]["plus"]["within_one_percent"], 96)
        self.assertEqual(result["direct"]["floating"]["repeat"]["plus"]["n"], 32)
        for group, size in (("arithmetic", 96), ("previous", 632), ("all", 728)):
            item = result["worker"][group]
            self.assertEqual((item["cases"], item["completed"]), (size, size))
            self.assertEqual(item["cpu_source"], {"wait_rusage": 48 * size})
        total = result["worker"]["all"]
        self.assertEqual([total["margins"][i]["plus"]["correct"] for i in ("near", "125", "150", "200")],
                         [224, 266, 555, 3578])
        self.assertEqual(total["times"]["methods"]["agreed_125"]["plus"]["both"], 182)
        self.assertEqual(total["growth"]["worker"]["readings"]["plus"]["within_130"], 82)
        self.assertEqual(total["growth"]["timer"]["readings"]["plus"]["within_130"], 103)
        for key in ("forward", "reverse"):
            score = total["decisions"]["plus"]
            self.assertEqual(score["held_out"][key]["correct"], 5351)
            self.assertEqual(score["winners"][key]["correct"], 74)

    def test_feedback_with_separate_short_and_long_deadlines(self):
        result = summary.score(summary.phase_replay.FEEDBACK)
        self.assertEqual(result["candidate"], summary.trial.FEEDBACK)
        self.assertEqual(result["direct"]["integer"]["repeat"]["plus"]["n"], 48)
        self.assertEqual(sum(v["repeat"]["plus"]["n"] for v in result["direct"].values()), 2416)
        for key, n, clear, decisions, winners in (
                ("all", 824, 192, 6058, 74), ("sequences", 96, 10, 703, 0),
                ("sustained", 36, 15, 268, 6), ("complexity", 24, 12, 183, 12),
                ("thresholds", 40, 16, 308, 5)):
            group = result["worker"][key]
            self.assertEqual((group["cases"], group["completed"], group["launches"]), (n, n, n * 48))
            self.assertEqual(max(group["deadlines"]), 256 if key in ("all", "sequences") else 2048)
            order = group["times"]["methods"]["agreed_125"]
            self.assertEqual((order["n"], order["plus"]["both"]), (clear, clear))
            score = group["decisions"]["plus"]
            for arm in ("forward", "reverse"):
                self.assertEqual(score["held_out"][arm]["correct"], decisions)
                self.assertEqual(score["winners"][arm]["correct"], winners)

    def test_both_deadline_grids_have_disjoint_totals(self):
        result = summary.score(summary.phase_replay.ROTATION)
        self.assertEqual(sum(v["repeat"]["plus"]["n"] for v in result["direct"].values()), 2524)
        self.assertEqual(result["direct"]["system"]["repeat"]["plus"]["n"], 36)
        total = result["combined"]
        self.assertEqual((total["cases"], total["completed"], total["launches"]), (996, 996, 47808))
        self.assertEqual(total["times"]["plus"]["agreed_125"], dict(n=260, correct=257))
        self.assertEqual([v["n"] for v in total["duration"].values()], [45, 536, 347, 55, 11, 2])
        for label in ("plus", "plus_reverse"):
            score = total["decisions"][label]
            self.assertEqual(score, dict(n=7712, correct=7326, missed_timeouts=368, false_timeouts=18,
                                         separated=238, winners=120))
            for field in ("n", "correct", "missed_timeouts", "false_timeouts", "winners"):
                self.assertEqual(sum(g[label][field] for g in total["by_limit"].values()), score[field])
        self.assertEqual(sum(g["separated"] for g in total["by_limit"].values()), 238)
        self.assertEqual(total["margins"]["200"]["plus"], 4995)
        self.assertEqual(total["by_limit"]["32"]["timeouts"], 67)
        self.assertEqual(total["by_limit"]["2"]["plus"]["missed_timeouts"], 126)

    def test_registered_comparison(self):
        result = summary.score()
        self.assertEqual(result["candidate"], summary.trial.PHASE)
        self.assertEqual(result["authority"], "diagnostic_only")
        for group, n in (("holdout", 240), ("all", 632)):
            report = result["worker"][group]
            self.assertEqual(report["cases"], n)
            self.assertEqual(report["launches"], 48 * n)
            self.assertEqual(report["times"]["absolute"]["worker"]["n"], report["completed"])
            control, phase = (report["decisions"][k] for k in ("base", "plus"))
            for name in ("cpu0", "cpu2"):
                self.assertEqual(control["held_out"][name], phase["held_out"][name])
                self.assertEqual(control["winners"][name], phase["winners"][name])
        pooled = result["worker"]["all"]
        self.assertEqual(pooled["cpu_source"], {"wait_rusage": 30336})
        growth = pooled["growth"]
        self.assertEqual((growth["median_delta_ns"], growth["outside_worker"], growth["censored"]),
                         (1_186_750, 48, 0))
        for clock, rising, close in (("worker", 199, 63), ("timer", 200, 84)):
            check = growth[clock]
            self.assertEqual((check["n"], check["larger"]), (200, rising))
            self.assertEqual(check["readings"]["plus"]["within_130"], close)
        margins = pooled["margins"]
        self.assertEqual(sum(v["n"] + v["split"] for v in margins.values()), 632 * 7)
        self.assertEqual([margins[k]["plus"]["correct"] for k in ("near", "125", "150", "200")],
                         [193, 233, 466, 3112])
        self.assertEqual(pooled["times"]["methods"]["agreed_125"]["plus"]["both"], 153)
        self.assertEqual(pooled["decisions"]["plus"]["winners"]["forward"]["correct"], 73)
        buf = StringIO()
        with redirect_stdout(buf):
            summary.brief(result)
        self.assertIn("30336 votes", buf.getvalue())
        self.assertIn("11520 votes", buf.getvalue())

    def test_traffic_includes_transfers_and_separate_dispersion_controls(self):
        result = summary.score(summary.phase_replay.TRAFFIC)
        direct = result["direct"]
        self.assertEqual((direct["dispersion"]["repeat"]["plus"]["n"],
                          direct["transfers"]["repeat"]["plus"]["n"]), (24, 48))
        for key, value in (("n", 2596), ("equal", 1463), ("within_one_percent", 2542)):
            self.assertEqual(sum(v["repeat"]["plus"][key] for v in direct.values()), value)
        total = result["combined"]
        self.assertEqual((total["cases"], total["completed"], total["launches"]), (1044, 1044, 50112))
        self.assertEqual(total["times"]["plus"]["agreed_125"], dict(n=273, correct=269))
        self.assertEqual([v["n"] for v in total["duration"].values()], [56, 561, 351, 63, 11, 2])
        for label in ("plus", "plus_reverse"):
            self.assertEqual(total["decisions"][label],
                             dict(n=8075, correct=7687, missed_timeouts=369, false_timeouts=19,
                                  separated=270, winners=167))
        self.assertEqual(total["margins"]["200"]["plus"], 5238)

    def test_writeback_replay_and_two_new_programs_share_one_meter(self):
        report = summary.score(summary.phase_replay.WRITEBACK)
        self.assertEqual(report["candidate"], summary.trial.WRITEBACK)
        self.assertEqual(report["direct"]["arrangements"]["repeat"]["plus"]["n"], 48)
        repeats = [g["repeat"]["plus"] for g in report["direct"].values()]
        self.assertEqual(tuple(sum(r[k] for r in repeats) for k in ("n", "equal", "within_one_percent")),
                         (3496, 2045, 3403))
        total = report["combined"]
        self.assertEqual((total["cases"], total["completed"], total["launches"]), (1660, 1660, 79680))
        times = total["times"]["plus"]
        self.assertEqual(times["agreed_125"], dict(n=446, correct=438))
        self.assertEqual((times["ratio_130"], times["time_130"]), (515, 558))
        for label in ("plus", "plus_reverse"):
            self.assertEqual(total["decisions"][label],
                             dict(n=12894, correct=12435, missed_timeouts=433, false_timeouts=26,
                                  separated=385, winners=260))
        self.assertEqual(total["stability"]["plus"],
                         dict(cases=1660, identical=965, within_1pct=1573, within_5pct=1660,
                              pairs=830, disjoint=818, matched=497, reversed=30, clear=334, matched_clear=331))

    def test_broad_memory_campaigns_reprice_the_whole_panel(self):
        # Each tuple fixes a complete acquisition, including cases where
        # reversing the first reading changes a deadline decision.
        phase = summary.phase_replay
        stability = {
            "address": dict(cases=1468, identical=878, within_1pct=1404, within_5pct=1468,
                            pairs=734, disjoint=729, matched=451, reversed=27,
                            clear=303, matched_clear=302),
            "branches": dict(cases=1612, identical=929, within_1pct=1532, within_5pct=1612,
                             pairs=806, disjoint=799, matched=485, reversed=30,
                             clear=328, matched_clear=325),
        }
        for campaign, new, repeat, times, durations, votes, outside in (
                (phase.FOOTPRINT, {"arrays": 40, "probes": 24}, (2660, 1519, 2607),
                 (1084, 282, 282), [60, 584, 361, 66, 11, 2],
                 (8382, (8007, 8006), (357, 358), (18, 18), 277, (184, 184)), 5459),
                (phase.OVERLAP, {"records": 24, "chains": 32}, (2716, 1550, 2664),
                 (1108, 289, 289), [60, 585, 374, 76, 11, 2],
                 (8568, (8179, 8179), (370, 370), (19, 19), 279, (184, 184)), 5583),
                (phase.DEPTH, {"routes": 48, "pointers": 24}, (2788, 1607, 2733),
                 (1156, 308, 302), [60, 588, 407, 85, 13, 3],
                 (8936, (8516, 8517), (401, 400), (19, 19), 294, (186, 186)), 5827),
                (phase.CURSORS, {"queries": 48}, (2836, 1644, 2776),
                 (1204, 325, 325), [60, 596, 429, 96, 17, 6],
                 (9306, (8890, 8889), (391, 392), (25, 25), 308, (202, 202)), 6096),
                (phase.RESIDENT, {"lineage": 24, "subsets": 48}, (2908, 1687, 2847),
                 (1228, 331, 331), [60, 605, 442, 98, 17, 6],
                 (9492, (9085, 9084), (384, 385), (23, 23), 312, (210, 210)), 6242),
                (phase.RECURRENCE, {"strings": 48, "transitions": 24}, (2980, 1734, 2915),
                 (1276, 349, 349), [64, 625, 455, 108, 18, 6],
                 (9867, (9456, 9456), (386, 386), (25, 25), 319, (218, 218)), 6533),
                (phase.TRAVERSAL, {"searches": 48, "workloads": 48, "guards": 48}, (3124, 1832, 3048),
                 (1372, 376, 376), [68, 673, 478, 122, 25, 6],
                 (10623, (10190, 10191), (408, 407), (25, 25), 345, (234, 234)), 7121),
                (phase.LAYOUT, {"scans": 48}, (3172, 1844, 3103),
                 (1420, 397, 392), [68, 685, 506, 130, 25, 6],
                 (10994, (10552, 10552), (416, 416), (26, 26), 357, (244, 244)), 7384),
                (phase.ADDRESS, {"structures": 48}, (3220, 1880, 3151),
                 (1468, 399, 393), [68, 706, 533, 130, 25, 6],
                 (11370, (10926, 10927), (417, 416), (27, 27), 357, (244, 244)), 7679),
                (phase.BRANCHES, {"grids": 48, "challenges": 96, "patterns": 84}, (3448, 2009, 3358),
                 (1612, 434, 426), [88, 798, 557, 138, 25, 6],
                 (12512, (12050, 12051), (435, 434), (27, 27), 377, (252, 252)), 8617),):
            with self.subTest(campaign=campaign.name):
                report = summary.score(campaign)
                direct = report["direct"]
                for group, n in new.items():
                    self.assertEqual(direct[group]["repeat"]["plus"]["n"], n)
                    if group in phase.EXTRA_CONTROLS:
                        self.assertIn("contrasts", direct[group])
                        self.assertNotIn(group, report["worker"])
                    else:
                        self.assertIn("times", direct[group])
                        self.assertEqual(report["worker"][group]["completed"], n)
                for key, n in zip(("n", "equal", "within_one_percent"), repeat, strict=True):
                    self.assertEqual(sum(v["repeat"]["plus"][key] for v in direct.values()), n)
                total = report["combined"]
                cases, clear, right = times
                self.assertEqual((total["cases"], total["completed"], total["launches"]),
                                 (cases, cases, 48 * cases))
                self.assertEqual(total["times"]["plus"]["agreed_125"], dict(n=clear, correct=right))
                self.assertEqual([v["n"] for v in total["duration"].values()], durations)
                eligible, correct, missed, extra, separated, winners = votes
                for i, label in enumerate(("plus", "plus_reverse")):
                    self.assertEqual(total["decisions"][label],
                                     dict(n=eligible, correct=correct[i], missed_timeouts=missed[i],
                                          false_timeouts=extra[i], separated=separated, winners=winners[i]))
                self.assertEqual(total["margins"]["200"]["plus"], outside)
                if campaign.name in stability:
                    self.assertEqual(total["stability"]["plus"], stability[campaign.name])
