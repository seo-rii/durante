"""End-to-end checks over the pinned ordinary worker and direct CPU samples."""
import json
from unittest import TestCase

from . import device_study as study


class DeviceStudy(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.score = study.registered_score()

    def test_builds_and_inputs_are_distinct_except_for_the_intended_pairs(self):
        specs = [spec for panel in study.PANELS.values() for spec in study.device.registered(panel)]
        self.assertEqual(len(specs), 480)
        self.assertEqual(len({s["input_sha256"] for s in specs}), 208)
        self.assertEqual(len({s["binary_sha256"] for s in specs}), 10)
        self.assertEqual(len({(s["input_sha256"], s["binary_sha256"]) for s in specs}), 480)
        self.assertEqual(sum(6 * len(study.device.registered(p)) for p in study.PANELS.values()), 2880)
        self.assertEqual(self.score["worker_launches"] + self.score["direct_launches"], 52800)

    def test_registered_design_and_first_measurement_orders(self):
        score = self.score
        self.assertEqual(score["authority"], "diagnostic_only")
        self.assertEqual(score["model_sha256"], study.model.FROZEN_SHA256)
        self.assertEqual((score["worker_launches"], score["direct_launches"]), (37440, 15360))
        for name, n, decisions, records in (
                ("standard", 256, 880, [(77, 80, 85), (145, 145, 79), (42, 48, 46)]),
                ("long", 64, 231, [(28, 30, 19), (30, 30, 33), (24, 24, 21)]),
                ("clang", 64, 231, [(31, 31, 10), (28, 28, 37), (24, 24, 22)]),
                ("window", 32, 110, [(9, 12, 9), (10, 10, 21), (8, 16, 5)]),
                ("memory", 64, 191, [(24, 24, 5), (44, 44, 24), (8, 11, 5)])):
            suite = score[name]
            self.assertEqual(suite["launches"], n * 2 * 15)
            self.assertEqual(suite["repeatability"]["unanimous"], decisions)
            self.assertEqual(suite["repeatability"]["flips"], int(name == "standard"))
            for key, (correct, total, within) in zip(("algorithms", "growth", "distribution"), records, strict=True):
                group = suite["comparisons"][key]
                stats = group["all"]
                self.assertEqual((stats["stable"]["durante"]["both"], stats["stable"]["n"]), (correct, total))
                self.assertEqual(stats["durante"]["worse_of_two"]["within"]["130"], within)
                self.assertEqual(stats["n"], total + stats["disagree"] + stats["unresolved"])
                self.assertEqual(len(group["details"]), n * 3 // 4 if key == "growth" else n // 2)
        flip, = score["standard"]["repeatability"]["changed_decisions"]
        self.assertEqual((flip["case"], flip["limit_ms"]), ("zerosum/180000/0/0/sort", 11))
        self.assertTrue(min(flip["estimates_ns"]) <= 11_000_000 < max(flip["estimates_ns"]))
        self.assertEqual(score["compiler"]["all"]["stable"]["durante"]["both"], 35)

    def test_visualized_ratios_and_contributions_are_from_actual_first_reports(self):
        html = study.html(self.score)
        self.assertNotIn("__DEVICE_REPORT_JSON__", html)
        data = json.loads(html.split('<script type="application/json" id="report">', 1)[1].split("</script>", 1)[0])
        self.assertEqual({k: len(v) for k, v in data["passes"].items()},
                         {"standard": 256, "long": 64, "clang": 64, "window": 32, "memory": 64})
        for cases in data["passes"].values():
            for limits in cases.values():
                self.assertEqual(set(limits), {"2", "4", "8", "16", "32", "64", "128", "256"})
                self.assertTrue(all(0 <= votes[cpu] <= 3 for votes in limits.values() for cpu in ("cpu0", "cpu2")))
        for name in ("standard", "long", "clang", "window", "memory", "compiler"):
            for axis in (["compiler"] if name == "compiler" else ["algorithms", "growth", "distribution"]):
                def details(src):
                    panel = src[name] if name == "compiler" else src[name]["comparisons"][axis]
                    return {(r["first"], r["second"]): r for r in panel["details"]}
                worker, direct = details(data), details(data["direct"])
                self.assertEqual(worker.keys(), direct.keys())
                for k, row in worker.items():
                    if name == "compiler":
                        self.assertIn(k[0].removeprefix("gcc/"), data["passes"]["long"])
                        self.assertIn(k[1].removeprefix("clang/"), data["passes"]["clang"])
                    else:
                        self.assertTrue(all(case in data["passes"][name] for case in k))
                    for d in ("forward", "reverse"):
                        one, paired = row[d], direct[k][d]
                        self.assertNotIn("first_wins", one)
                        self.assertLessEqual(paired["first_wins"] + paired["second_wins"], 16)
                        self.assertEqual(one["contributions_ms"], paired["contributions_ms"])
                        a, b = one["first_estimate_ns"], one["second_estimate_ns"]
                        self.assertEqual(one["durante"], b / a)
                        self.assertEqual(one["durante"], paired["durante"])
                        for comparison in (one, paired):
                            self.assertGreater(comparison["first_cpu"], 0)
                            self.assertGreater(comparison["later_cpu"], 0)
                        # Each side rounds up once. Their difference can move by less than one ns.
                        self.assertLess(abs(sum(one["contributions_ms"].values()) * 1e6 - (b - a)), 1)
        base = data["window"]["comparisons"]["distribution"]["details"]
        multisets = [r for r in base if r["first"].endswith("/two_multisets")]
        self.assertEqual(len(multisets), 8)
        for row in multisets:
            self.assertTrue(row["stable"])
            for direction in ("forward", "reverse"):
                self.assertLess(row[direction]["native"], 1)
                self.assertGreater(row[direction]["durante"], 1)

    def test_one_native_measurement_and_one_estimate_have_the_same_target(self):
        for key, worker, direct in (
                ("standard", (100, 103, 113, 94, 78), (113, 112, 122, 125, 96)),
                ("long", (32, 29, 32, 29, 18), (31, 28, 32, 31, 14)),
                ("clang", (31, 31, 31, 29, 12), (32, 32, 32, 27, 16)),
                ("window", (14, 10, 14, 14, 8), (15, 12, 16, 15, 14)),
                ("memory", (26, 28, 28, 29, 4), (31, 30, 32, 31, 5))):
            for panel, expected in ((self.score[key], worker), (self.score["direct"][key], direct)):
                for group in panel["comparisons"].values():
                    info = group["first_runs"]
                    self.assertEqual(info["n"], info["disagree"] + info["tied"] + info["agreed"]["n"])
                    self.assertLessEqual(info["agreed_125"]["n"], info["agreed"]["n"])
                summary = panel["comparisons"]["algorithms"]["first_runs"]
                agreed = summary["agreed"]
                self.assertEqual((agreed["cpu"]["both"], agreed["durante"]["both"], agreed["n"],
                                  summary["cpu"]["worse_of_two"]["within"]["130"],
                                  summary["durante"]["worse_of_two"]["within"]["130"]), expected)

    def test_thresholds_count_distinct_pairs_including_the_closer_ones(self):
        for summaries, expected in (
                (self.score, {
                    "150": (127, 82, 31, 114, 70, 106, 65),
                    "200": (61, 155, 24, 58, 143, 57, 139),
                    "400": (26, 209, 5, 25, 208, 11, 206)}),
                (self.score["direct"], {
                    "150": (128, 101, 11, 117, 91, 109, 80),
                    "200": (65, 168, 7, 64, 163, 61, 149),
                    "400": (24, 212, 4, 23, 210, 10, 209)})):
            for cutoff, counts in expected.items():
                groups = [summaries[name]["comparisons"]["algorithms"]["first_runs"]["slowdowns"][cutoff]
                          for name in study.PANELS]
                totals = [sum(g[k] for g in groups) for k in ("slower", "closer", "unresolved")]
                self.assertEqual(sum(totals), 240)
                for key in ("cpu", "durante"):
                    totals.extend(sum(g[key][k] for g in groups) for k in ("detected", "closer"))
                    self.assertFalse(any(g[key]["opposite_on_either_core"] for g in groups))
                self.assertEqual(tuple(totals), counts)

    def test_distinct_pairs_and_shared_limits_are_counted_separately(self):
        for panel, expected in (
                ("standard", (48, 39, 6, 43, 40, 39, 34, 31, 30, 1919, 1890, 1941, 1910, 256, 225)),
                ("long",     (32, 23, 7, 31, 31, 23, 22, 22, 14, 491, 465, 494, 466, 46, 28)),
                ("clang",    (31, 22, 7, 30, 30, 18, 21, 21, 9, 487, 460, 491, 463, 54, 31)),
                ("window",   (6, 6, 0, 6, 5, 0, 6, 5, 0, 249, 244, 250, 244, 32, 26)),
                ("memory",   (34, 20, 12, 31, 31, 18, 17, 17, 8, 495, 463, 500, 468, 62, 35))):
            votes = self.score["limits"][panel]["joint"]
            self.assertEqual(votes["prediction_flips"], 0)
            w, bounds = votes["winners"], votes["boundaries"]
            for direction in ("forward", "reverse"):
                keys = ("cpu2", "cpu0", direction)
                self.assertEqual((w["n"], w["distinct_pairs"], w["repeated_pairs"],
                                  *(w[k]["correct"] for k in keys), *(w[k]["all_limits_correct"] for k in keys),
                                  votes["consensus"], votes[direction]["consensus"]["correct"],
                                  votes["held_out"][direction]["n"], votes["held_out"][direction]["correct"],
                                  bounds["bracketed"], bounds["held_out"][direction]["both"]), expected)
        all_pairs = self.score["pooled_winners"]
        self.assertEqual((all_pairs["n"], all_pairs["distinct_pairs"], all_pairs["repeated_pairs"]), (151, 110, 32))
        for key, correct, full in (("cpu2", 141, 100), ("cpu0", 137, 96), ("forward", 98, 61), ("reverse", 98, 61)):
            item = all_pairs[key]
            self.assertEqual((item["correct"], item["all_limits_correct"], item["inverted"]), (correct, full, 0))
        for direction in ("forward", "reverse"):
            item = all_pairs[direction]
            self.assertEqual((item["both_pass"], item["both_timeout"]), (47, 6))
            best = all_pairs["scale_ceiling"]
            self.assertEqual(best[direction], dict(ordered=146, maximum=102, monotone=120))
            self.assertEqual(best[direction + "_work"], dict(ordered=136, maximum=100, monotone=117))

    def test_deadline_denominators_and_held_out_votes(self):
        for key, cases in (("standard", 256), ("long", 64), ("clang", 64), ("window", 32), ("memory", 64)):
            with self.subTest(key=key):
                self.check_limits(key, cases)

    def check_limits(self, panel, cases):
        limits = self.score["limits"][panel]
        cells = 8 * cases
        self.assertEqual(limits["launches"], cells * 6)
        for key in ("cpu2", "cpu0"):
            result = limits[key]
            self.assertEqual(result["launches"], cells * 3)
            self.assertEqual(result["host"]["cpu"], int(key[-1]))
            for source in result["predictions"].values():
                ordinary = source["ordinary"]
                votes = ordinary["all"]["unanimous"]
                self.assertEqual(ordinary["all"]["split_cells"] + votes["n"], cells)
                pairs = ordinary["paired_limits"]
                self.assertEqual(sum(pairs[k] for k in ("correct", "both_pass", "both_timeout", "inverted")),
                                 pairs["separated"])
                if key == "cpu2" and panel == "standard":
                    self.assertEqual((votes["n"], votes["correct"], votes["missed_timeouts"],
                                      votes["false_timeouts"]), (1972, 1930, 33, 9))
                    self.assertEqual((pairs["correct"], pairs["separated"], pairs["inverted"]), (37, 48, 0))
        joint = limits["joint"]
        self.assertEqual(joint["n"], cells)
        self.assertEqual(joint["consensus"] + joint["conflict"], joint["both_unanimous"])
        self.assertEqual(sum(x["consensus"] for x in joint["by_limit"].values()), joint["consensus"])
        bounds = joint["boundaries"]
        self.assertEqual(bounds["inputs"], cases)
        self.assertEqual(sum(bounds[k] for k in ("bracketed", "one_sided", "crossed", "neither")), cases)
        self.assertEqual(bounds["one_sided"], bounds["timeout_only"] + bounds["finish_only"])
        self.assertLessEqual(bounds["timeout_at_max"], bounds["timeout_only"])
        self.assertLessEqual(bounds["finish_at_min"], bounds["finish_only"])
        for results in bounds["held_out"].values():
            failures = results["missed_timeouts"] + results["false_timeouts"] - results["both_wrong"]
            self.assertEqual(results["both"] + failures, bounds["bracketed"])
        for arm, votes in joint["held_out"].items():
            self.assertEqual(votes["n"], joint["held_out"]["cpu0"]["n"])
            self.assertEqual(votes["n"], votes["correct"] + votes["missed_timeouts"] + votes["false_timeouts"])
        for d in ("forward", "reverse"):
            self.assertEqual(sum(joint[d]["first"].values()), cells)
            self.assertEqual(joint[d]["consensus"]["n"], joint["consensus"])
