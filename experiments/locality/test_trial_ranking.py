"""Four distinct executables must solve the same input with the same answer."""
from copy import deepcopy
from itertools import product
from unittest import TestCase

from . import trial_ranking as ranking
from collect import Invalid


def data():
    specs, clocks = [], {}
    for sample in ("8", "32"):
        for i, (compiler, method) in enumerate(product(("gcc", "rust"), ("a", "b"))):
            build = f"{compiler}-{method}"
            label = f"{build}/{sample}"
            specs.append(dict(problem="p", label=label, method=method, binary_sha256=build,
                              input_bytes=1, input_sha256=sample, expected_sha256=sample))
            times = (80, 100, 120, 160) if sample == "8" else (100, 200, 80, 140)
            clocks["p", label] = [dict.fromkeys(ranking.SOURCES, times[i]) for _ in ranking.worker.CPUS]
    return specs, clocks


class FourBuilds(TestCase):
    def test_projected_clocks_need_no_unrelated_timer_columns(self):
        specs, clocks = data()
        runs = {key: [dict(target_x2=2 * row["plus"], projected=row["plus"]) for row in pair]
                for key, pair in clocks.items()}
        readings = ("projected",)
        matched, totals, _ = ranking.aligned(specs, runs, sources=("target_x2", *readings))
        summary = ranking.selection(totals, "target_x2", readings=readings)
        self.assertEqual(list(summary["readings"]), ["projected"])
        self.assertEqual(summary["readings"]["projected"]["within"]["100"], 1)
        for item in ranking.pairs(matched, "target_x2", readings=readings).values():
            self.assertEqual(item["readings"]["projected"]["ordered"], item["agreed"])
        next(iter(runs.values()))[0]["projected"] = 0
        with self.assertRaisesRegex(ValueError, "invalid clock"):
            ranking.aligned(specs, runs, sources=("target_x2", *readings))

    def test_ties_take_worst_real_time_on_their_own_cpu(self):
        specs, clocks = data()
        clocks["p", "rust-a/8"][0]["plus"] = 80
        clocks["p", "gcc-b/32"][1]["plus"] = 60
        groups, totals, missing = ranking.aligned(list(reversed(specs)), clocks)
        self.assertEqual(missing, dict(inputs=0, problems=0))
        for target in ranking.TARGETS:
            result = ranking.selection(groups, target)
            self.assertEqual((result["clear"], result["n"]), (2, 2))
            self.assertEqual(result["readings"]["base"]["clear_correct"], 2)
            scores = result["readings"]["plus"]
            self.assertEqual((scores["tied"], scores["clear_correct"]), (1, 0))
            self.assertEqual((scores["worst"], scores["worst_factor"]), ("p/32", 2.5))
            self.assertEqual([scores["within"][k] for k in ("125", "150", "200")], [0, 1, 1])
            self.assertEqual(result["cases"]["p/8"]["choices"]["plus"]["winners"],
                             [["gcc-a", "rust-a"], ["gcc-a"]])
            full = ranking.selection(totals, target)
            self.assertEqual(full["cases"]["p"]["expected"], [["gcc-a"], ["gcc-a"]])
            self.assertEqual(full["clear"], 0)
            self.assertEqual(totals["p"]["gcc-a"][0][target], 180)

    def test_ambiguous_reference_and_all_six_pairs(self):
        specs, clocks = data()
        del specs[4:]
        clocks = {k: v for k, v in clocks.items() if k[1].endswith("/8")}
        clocks["p", "rust-b/8"][0]["plus"] = 70
        clocks["p", "rust-b/8"][1]["plus"] = 70
        inputs, _, _ = ranking.aligned(specs, clocks)
        target = ranking.growth.WORKER
        result = ranking.pairs(inputs, target)
        self.assertEqual([v["n"] for v in result.values()], [2, 2, 2])
        self.assertEqual([v["clear"] for v in result.values()], [2, 2, 1])
        self.assertEqual([v["readings"]["plus"]["inverted"] for v in result.values()], [1, 1, 1])
        for other in (79, 80, 99):
            clocks["p", "gcc-b/8"][1][target] = other
            self.assertEqual(ranking.selection(inputs, target)["clear"], 0)
            self.assertEqual(ranking.pairs(inputs, target)["methods"]["agreed"], 1 + (other > 80))

    def test_incomplete_and_malformed_groups(self):
        specs, clocks = data()
        for field in ("input_bytes", "input_sha256", "expected_sha256", "binary_sha256", "method"):
            changed = deepcopy(specs)
            changed[0][field] = "other"
            with self.subTest(field=field), self.assertRaises(Invalid):
                ranking.aligned(changed, clocks)
        for rows in (specs[:-1], specs + specs[:1]):
            with self.assertRaises(Invalid):
                ranking.aligned(rows, clocks)
        bad = deepcopy(specs)
        for row in bad:
            row["binary_sha256"] = "repeated"
        with self.assertRaisesRegex(Invalid, "repeated"):
            ranking.aligned(bad, clocks)
        for value in (0, -1, True, 1.1):
            bad = deepcopy(clocks)
            bad["p", "rust-b/8"][1]["plus"] = value
            with self.assertRaisesRegex(Invalid, "clock"):
                ranking.aligned(specs, bad)
        del clocks["p", "rust-b/8"]
        groups, totals, missing = ranking.aligned(specs, clocks)
        self.assertEqual((groups.keys(), totals.keys()), ({"p/32"}, set()))
        self.assertEqual(missing, dict(inputs=1, problems=1))
        self.assertIsNone(ranking.selection(totals, ranking.growth.DIRECT)["readings"]["plus"]["worst"])

    def test_measurements_before_the_new_memory_controls(self):
        result = ranking.score(ranking.phase_replay.ROTATION)
        self.assertEqual(result["censored"], dict(inputs=0, problems=0))
        for target, level, n, clear, correct, exact, close in (
                ("worker_later", "inputs", 249, 51, 49, 139, 228),
                ("worker_later", "problems", 26, 8, 7, 18, 24),
                ("timer_later", "inputs", 249, 88, 85, 171, 242),
                ("timer_later", "problems", 26, 10, 10, 19, 25)):
            group = result["results"][target][level]
            reading = group["readings"]["plus"]
            self.assertEqual((group["n"], group["clear"], reading["clear_correct"]), (n, clear, correct))
            self.assertEqual((reading["within"]["100"], reading["within"]["125"]), (exact, close))
            self.assertEqual(reading["worst"].split("/")[0], "paircounts")

    def test_traffic_recovers_frequency_table_but_misses_initialization(self):
        result = ranking.score(ranking.phase_replay.TRAFFIC)
        self.assertEqual(result["censored"], dict(inputs=0, problems=0))
        for target, level, n, clear, correct, exact, close in (
                ("worker_later", "inputs", 261, 51, 50, 144, 241),
                ("worker_later", "problems", 29, 8, 7, 20, 27),
                ("timer_later", "inputs", 261, 89, 87, 177, 253),
                ("timer_later", "problems", 29, 10, 10, 21, 28)):
            group = result["results"][target][level]
            reading = group["readings"]["plus"]
            self.assertEqual((group["n"], group["clear"], reading["clear_correct"]), (n, clear, correct))
            self.assertEqual((reading["within"]["100"], reading["within"]["125"]), (exact, close))
            self.assertEqual(reading["worst"].split("/")[0], "prefilled")

    def test_four_builds_on_memory_campaigns(self):
        phase = ranking.phase_replay
        for campaign, expected in (
                (phase.FOOTPRINT, ((271, 51, 50, 149, 253), (31, 8, 7, 22, 30),
                                   (271, 90, 88, 184, 262), (31, 10, 10, 23, 31))),
                (phase.OVERLAP, ((277, 53, 51, 152, 257), (32, 8, 7, 23, 31),
                                 (277, 92, 89, 188, 267), (32, 11, 11, 24, 32))),
                (phase.DEPTH, ((289, 59, 55, 158, 266), (34, 10, 9, 25, 33),
                               (289, 99, 94, 196, 275), (34, 12, 12, 26, 34))),
                (phase.CURSORS, ((301, 61, 57, 164, 275), (36, 10, 9, 26, 35),
                                 (301, 101, 96, 204, 287), (36, 12, 12, 28, 36))),
                (phase.RESIDENT, ((307, 61, 57, 165, 279), (37, 10, 9, 26, 36),
                                  (307, 101, 96, 204, 292), (37, 12, 12, 28, 37))),
                (phase.RECURRENCE, ((319, 66, 61, 172, 289), (39, 10, 9, 27, 38),
                                    (319, 107, 102, 212, 302), (39, 12, 12, 30, 39))),
                (phase.TRAVERSAL, ((343, 73, 65, 182, 309), (43, 12, 10, 28, 41),
                                   (343, 114, 108, 228, 326), (43, 14, 13, 31, 42))),
                (phase.LAYOUT, ((355, 79, 65, 184, 312), (45, 14, 10, 28, 41),
                                (355, 123, 109, 229, 328), (45, 16, 13, 31, 42))),
                (phase.ADDRESS, ((367, 79, 67, 187, 324), (47, 14, 10, 28, 43),
                                 (367, 123, 112, 232, 337), (47, 16, 13, 31, 44))),
                (phase.BRANCHES, ((403, 84, 71, 208, 358), (53, 15, 11, 30, 48),
                                  (403, 132, 120, 258, 372), (53, 17, 14, 32, 49))),):
            with self.subTest(campaign=campaign.name):
                report = ranking.score(campaign)
                self.assertEqual(report["censored"], dict(inputs=0, problems=0))
                selected = []
                for clock in ("worker_later", "timer_later"):
                    for scope in ("inputs", "problems"):
                        group = report["results"][clock][scope]
                        reading = group["readings"]["plus"]
                        selected.append((group["n"], group["clear"], reading["clear_correct"],
                                         reading["within"]["100"], reading["within"]["125"]))
                self.assertEqual(tuple(selected), expected)
