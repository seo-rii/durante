"""Test order changes independently of the first vote and repeated pairs."""
from copy import deepcopy
from unittest import TestCase

from . import trial_switches as switches
from collect import Invalid


def fixture():
    problem = "thresholds"
    panels = switches.replay.transfer_score(switches.replay.THRESHOLDS)["panels"]
    specs = switches.worker.limits.registered(switches.worker.limits.THRESHOLDS)
    observed = {}
    for spec in specs:
        key = spec["label"]
        b, n, q = key.split("/")
        fast = b.endswith("-scan") == (q != "512")
        target = 100 if fast else 125
        predicted = target if n == "131072" else 225 - target
        observed[problem, key] = [dict(cpu=cpu, worker=target, target_x2=2*target,
                                       timer=r["references"][0], base=target, plus=predicted)
                                  for cpu, r in zip(switches.worker.CPUS,
                                                    panels[problem]["arms"]["base"]["timings"][key], strict=True)]
    return panels, specs, observed


class Switches(TestCase):
    def test_all_four_winners_required(self):
        a, b = [{"worker_later": 100}] * 2, [{"worker_later": 125}] * 2
        self.assertEqual(switches.winner(a, b, "worker_later"), 0)
        for ns in (124, 100, 80):
            self.assertIsNone(switches.winner(a, [b[0], {"worker_later": ns}], "worker_later"))
        with self.assertRaises(Invalid):
            switches.winner(a[:1], b[:1], "worker_later")
        for first, second, expected in (
                ([0, 1], [1, 0], "inverted_switch"), ([0, 1], [1, 1], "missed_switch"),
                ([0, 0], [0, 1], "false_switch"), ([1, 1], [0, 0], "inverted_same"),
                ([1, 0], [None, 0], "tie_or_split")):
            self.assertEqual(switches.classify(first, second), expected)

    def test_outer_queries_and_unique_builds(self):
        panels, specs, observations = fixture()
        score = switches.summary(panels, specs, observations)
        self.assertEqual(score["rectangles"], 14)
        held = score["worker_later"]
        self.assertEqual((held["switches"], held["same"], held["unresolved"]), (4, 10, 0))
        self.assertEqual(held["readings"]["plus"]["correct_switch"], 2)
        self.assertEqual(held["readings"]["plus"]["inverted_switch"], 2)
        self.assertEqual(held["distinct_switches"]["n"], 2)
        self.assertEqual(held["distinct_switches"]["plus"], 0)
        self.assertEqual(held["distinct_switches"]["base"], 2)
        key = ("thresholds", "gcc-scan/131072/2")
        observations[key][0]["worker"] = 125
        result = switches.summary(panels, specs, observations)["worker_later"]
        self.assertEqual(result["switches"], 4)
        self.assertEqual(result["readings"]["worker"]["correct_switch"], 3)
        del observations[key]
        censored = switches.summary(panels, specs, observations)
        self.assertEqual(censored["censored"], 2)
        self.assertEqual(censored["worker_later"]["switches"], 3)
        remaining = [s for s in specs if s["label"] != key[1]]
        self.assertEqual(switches.summary(panels, remaining, observations)["outside_worker"], 2)

    def test_unmatched_or_changed_inputs(self):
        panels, specs, observations = fixture()
        for change in ("missing", "duplicate", "swapped"):
            broken = deepcopy(panels["thresholds"])
            for arm in broken["arms"].values():
                edges = arm["queries"]["pairs"]
                if change == "missing":
                    edges.pop()
                elif change == "duplicate":
                    edges.append(edges[0])
                else:
                    pairs = arm["methods"]["pairs"]
                    pairs[0] = (pairs[0][0], pairs[1][1])
            with self.subTest(change=change), self.assertRaises(Invalid):
                list(switches.rectangles("thresholds", broken))
        specs[0]["binary_sha256"] = "0" * 64
        with self.assertRaisesRegex(Invalid, "different executable"):
            switches.summary(panels, specs, observations)

    def test_measured_input_changes(self):
        result = switches.score()
        self.assertEqual((result["rectangles"], result["outside_worker"], result["censored"]), (630, 96, 0))
        for key, same, changes, unclear, base_errors in (
                ("worker_later", 185, 13, 336, 2), ("timer_later", 248, 16, 270, 3)):
            scored = result[key]
            self.assertEqual((scored["same"], scored["switches"], scored["unresolved"]), (same, changes, unclear))
            self.assertEqual(scored["readings"]["base"]["false_switch"], base_errors)
            self.assertEqual(scored["readings"]["plus"]["correct_switch"], changes)
            self.assertEqual(scored["readings"]["plus"]["correct_same"], same)
            self.assertEqual((scored["distinct_switches"]["n"], scored["distinct_switches"]["plus"]), (6, 6))
            new = [row for row in scored["details"] if row["problem"] == "thresholds"]
            self.assertEqual(len(new), 4)
            self.assertTrue(all(row["axis"] == "queries" and row["winners"][key] == [0, 1] for row in new))

    def test_rotation_changes_and_ambiguous_rectangles(self):
        from . import phase_replay

        result = switches.score(phase_replay.ROTATION)
        self.assertEqual((result["rectangles"], result["outside_worker"], result["censored"]), (658, 96, 0))
        for key, same, changes, unclear, switched, kept in (
                ("worker_later", 197, 16, 349, 15, 195), ("timer_later", 262, 21, 279, 18, 259)):
            rows = result[key]
            self.assertEqual((rows["same"], rows["switches"], rows["unresolved"]), (same, changes, unclear))
            self.assertEqual(rows["readings"]["plus"]["correct_switch"], switched)
            self.assertEqual(rows["readings"]["plus"]["correct_same"], kept)
            self.assertEqual((rows["distinct_switches"]["n"], rows["distinct_switches"]["plus"]), (8, 7))

    def test_traffic_replays_both_references(self):
        from . import phase_replay

        result = switches.score(phase_replay.TRAFFIC)
        self.assertEqual((result["rectangles"], result["outside_worker"], result["censored"]), (676, 96, 0))
        for key, same, changes, unclear, kept in (
                ("worker_later", 202, 16, 362, 200), ("timer_later", 272, 21, 287, 269)):
            rows = result[key]
            self.assertEqual((rows["same"], rows["switches"], rows["unresolved"]), (same, changes, unclear))
            self.assertEqual(rows["readings"]["plus"]["correct_switch"], changes)
            self.assertEqual(rows["readings"]["plus"]["correct_same"], kept)
            self.assertEqual((rows["distinct_switches"]["n"], rows["distinct_switches"]["plus"]), (8, 8))

    def test_both_clocks_on_memory_campaigns(self):
        from . import phase_replay as phase

        for campaign, rectangles, expected in (
                (phase.FOOTPRINT, 680, ((202, 16, 366, 202, 16, 8, 8), (272, 21, 291, 272, 21, 8, 8))),
                (phase.OVERLAP, 690, ((205, 16, 373, 205, 16, 8, 8), (276, 21, 297, 276, 21, 8, 8))),
                (phase.DEPTH, 710, ((217, 17, 380, 212, 17, 9, 9), (288, 22, 304, 283, 22, 9, 9))),
                (phase.CURSORS, 730, ((222, 23, 389, 222, 23, 11, 11), (294, 28, 312, 294, 28, 11, 11))),
                (phase.RESIDENT, 740, ((222, 25, 397, 222, 25, 13, 13), (294, 30, 320, 294, 30, 13, 13))),
                (phase.RECURRENCE, 760, ((227, 32, 405, 227, 32, 16, 16), (299, 36, 329, 299, 36, 15, 15))),
                (phase.TRAVERSAL, 800, ((237, 33, 434, 237, 33, 17, 17), (312, 37, 355, 312, 37, 16, 16))),
                (phase.LAYOUT, 820, ((248, 37, 439, 244, 33, 19, 17), (323, 42, 359, 319, 38, 18, 16))),
                (phase.ADDRESS, 840, ((248, 37, 459, 244, 34, 19, 17), (323, 42, 379, 319, 39, 18, 16))),
                (phase.BRANCHES, 900, ((253, 43, 508, 248, 40, 24, 22), (329, 53, 422, 325, 50, 24, 22))),):
            report = switches.score(campaign)
            self.assertEqual((report["rectangles"], report["outside_worker"], report["censored"]),
                             (rectangles, 96, 0))
            for key, counts in zip(("worker_later", "timer_later"), expected, strict=True):
                with self.subTest(campaign=campaign.name, clock=key):
                    rows = report[key]
                    reading = rows["readings"]["plus"]
                    distinct = rows["distinct_switches"]
                    self.assertEqual((rows["same"], rows["switches"], rows["unresolved"],
                                      reading["correct_same"], reading["correct_switch"],
                                      distinct["n"], distinct["plus"]), counts)
