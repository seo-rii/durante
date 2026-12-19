"""Check the two registrations and the archived crossover, without rerunning solvers."""
from collections import Counter, defaultdict
from copy import deepcopy
from statistics import median
import unittest

from experiments.locality import dependency_controls as controls


class Registrations(unittest.TestCase):
    def test_native_samples_and_reused_binaries(self):
        cases = controls.registrations()
        self.assertEqual(len(cases), 16)
        self.assertEqual({len(c["gce_samples_ns"]) for c in cases.values()}, {8})
        groups = defaultdict(set)
        for name, spec in cases.items():
            groups[spec["binary_sha256"]].add(name)
        self.assertEqual(len(groups), 14)
        self.assertEqual({frozenset(group) for group in groups.values() if len(group) > 1},
                         {frozenset((a, b)) for a, b in controls.ALIASES.items()})

    def test_three_orders_per_elf(self):
        order = defaultdict(list)
        for repeat, name, arm in controls.schedule(controls.registrations()):
            order[repeat, name].append(arm)
        self.assertEqual(len(order), 3 * 14)
        for _, name in order:
            for position in range(3):
                self.assertCountEqual([order[r, name][position] for r in range(3)], controls.ARMS)


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = controls.registrations()
        cls.capture = controls.read()

    def test_reject_changed_capture(self):
        row = next(r for r in self.capture["rows"] if r["arm"] == "v15")
        for key, value in (("binary_sha256", "0" * 64), ("instructions", row["instructions"] + 1),
                           ("movs_bytes", 1), ("repeat", False), ("activity", {})):
            changed = deepcopy(self.capture)
            changed["rows"][self.capture["rows"].index(row)][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                controls.validate(changed, self.cases)
        for rows in (self.capture["rows"][:-1], self.capture["rows"][::-1]):
            with self.assertRaises(ValueError):
                controls.validate(dict(self.capture, rows=rows), self.cases)
        with self.assertRaises(ValueError):
            controls.validate(dict(self.capture, meta=dict(self.capture["meta"], clock=False)), self.cases)

    def test_same_counters_can_require_incompatible_prices(self):
        group, = controls.score(self.capture, self.cases)["identical_counts"]
        self.assertEqual(set(group["medians_ns"]), {
            "div_small_serial", "div_large_serial", "div_mov_serial",
            "div_small_parallel", "div_large_parallel"})
        self.assertEqual(group["minimum_worst_error_pct"], 36.27)
        self.assertEqual(group["best_observed_ranges_pct"], 35.81)
        # A single divergent repeat rules the binary out, even if a
        # zero-priced field changed and the prediction stayed identical.
        alternate = deepcopy(self.capture)
        row = next(r for r in alternate["rows"]
                   if r["case"] == "dependency_div_mov_serial" and r["arm"] == "v15")
        row["activity"]["branch_pairs"] -= 1
        group, = controls.score(alternate, self.cases)["identical_counts"]
        self.assertNotIn("div_mov_serial", group["medians_ns"])

    def test_native_targets_and_local_costs_are_separate(self):
        result = controls.score(self.capture, self.cases)
        self.assertEqual(result["distinct_elf"]["n"], 14)
        self.assertEqual(result["calibration"]["n"], 4)
        self.assertEqual(result["outside_fit"]["n"], 10)
        self.assertEqual(result["calibration"]["within_30pct"] + result["outside_fit"]["within_30pct"],
                         result["distinct_elf"]["within_30pct"])
        self.assertEqual(Counter(r["arm"] for r in self.capture["rows"]), dict.fromkeys(controls.ARMS, 42))
        for name, spec in self.cases.items():
            work = result["workloads"][name]
            self.assertEqual(work["calibration"], name.startswith(("load_l1_", "load_large_")))
            self.assertEqual(work["gce_median_ns"], median(spec["gce_samples_ns"]))
            if name in controls.ALIASES:
                original = result["workloads"][controls.ALIASES[name]]
                self.assertEqual(work["predicted_ns"], original["predicted_ns"])
        changed = deepcopy(self.capture)
        for row in changed["rows"]:
            row["cpu_ns"] *= 2
            row["wall_ns"] *= 2
        other = controls.score(changed, self.cases)
        self.assertEqual(result["workloads"], other["workloads"])
        diagnostic = result["native_comparison"]
        self.assertEqual(diagnostic["local_host"], self.capture["meta"]["model"])
        self.assertEqual(set(diagnostic["by_elf"]), self.cases.keys() - controls.ALIASES.keys())
        for name, row in diagnostic["by_elf"].items():
            local = [r["cpu_ns"] for r in self.capture["rows"]
                     if r["arm"] == "native" and r["case"] == "dependency_" + name]
            samples = [ns for key, spec in self.cases.items() if controls.ALIASES.get(key, key) == name
                       for ns in spec["gce_samples_ns"]]
            self.assertEqual(row, dict(local_ns=median(local), gce_ns=median(samples),
                                       local_over_gce=round(median(local) / median(samples), 4),
                                       ratio_range=[round(min(local) / max(samples), 4),
                                                    round(max(local) / min(samples), 4)]))
            changed_row = other["native_comparison"]["by_elf"][name]
            self.assertEqual(changed_row["local_ns"], 2 * row["local_ns"])
            self.assertEqual(changed_row["gce_ns"], row["gce_ns"])
        self.assertEqual(other["local_cpu_ns"], {k: 2 * v for k, v in result["local_cpu_ns"].items()})
