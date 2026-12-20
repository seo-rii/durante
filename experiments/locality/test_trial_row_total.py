"""Check the cumulative comparison and both decoder contrasts against the original readings."""
from dataclasses import replace
from functools import partial
from statistics import median
from unittest import TestCase
from unittest.mock import patch

from . import trial_row_total as study, trial_run
from collect import Invalid


class RowTotal(TestCase):
    def test_original_and_final_clients_keep_the_registered_inputs(self):
        previous = study.trial_warm_rows
        self.assertEqual(study.CLIENTS["base"], study.trial_rows.CLIENTS["base"])
        self.assertEqual(study.CLIENTS["plus"], previous.CLIENTS["plus"])
        self.assertEqual(study.CLIENTS["plus"], trial_run.BACKPORT_WARM_ROWS)
        self.assertEqual(study.PANELS.keys(), previous.PANELS.keys() | {"codebook"})
        for key, panel in previous.PANELS.items():
            self.assertEqual(study.PANELS[key], replace(panel, clients=study.CLIENTS))
        earlier = [s for key in previous.PANELS for s in previous.cases(key)]
        self.assertEqual(len(earlier), 2_122)
        cases = study.cases("codebook")
        self.assertEqual(len(cases), 24)
        self.assertEqual({s["name"] for s in cases}, {"codebook/" + name for name in study.codebook.labels()})
        for field, count in (("binary", 4), ("stdin", 6)):
            hashes = {s[field] for s in cases}
            self.assertEqual(len(hashes), count)
            self.assertTrue(hashes.isdisjoint(s[field] for s in earlier))
        for width, order in study.codebook.SAMPLES:
            sample = [s for s in cases if s["name"].endswith(f"/{width}/{order}")]
            self.assertEqual(len({s["binary"] for s in sample}), 4)
            self.assertEqual(len({(s["stdin"], s["stdout"]) for s in sample}), 1)

    def test_reject_wrong_cpu_and_previous_client_archives(self):
        for cpu in (0, 3, True, 1.0):
            with self.assertRaises(Invalid):
                study.read("codebook", cpu)
        with patch.dict(study.PINS["codebook"], {1: study.PINS["codebook"][2]}), self.assertRaises(Invalid):
            study.read("codebook", 1)
        data = study.trial_warm_rows.read("walk", 1)
        frozen = study.entry.model.read_model()
        with self.assertRaisesRegex(Invalid, "protocol"):
            study.entry.checked(data, 1, study.cases("walk"), frozen, study.PANELS["walk"])

    def test_decoder_ratios_use_same_cpu_native_medians_and_first_estimates(self):
        panel, cases = study.PANELS["codebook"], study.cases("codebook")
        report = study.automaton.evaluate(panel, partial(study.read, "codebook"), cases, study.contrasts)
        inputs, methods = report["ratios"], report["methods"]["ratios"]
        self.assertEqual(len(inputs), 12)
        self.assertEqual(len(methods), 12)
        frozen = study.entry.model.read_model()
        for cpu in (1, 2):
            groups = study.entry.checked(study.read("codebook", cpu), cpu, cases, frozen, panel)
            times = {}
            for name, arms in groups.items():
                result = report["cases"][name][cpu]
                self.assertEqual(len(arms["native"]), 8)
                times[name] = dict(native=median(arms["native"]))
                self.assertEqual(result["native_x2"], 2 * times[name]["native"])
                for arm in study.CLIENTS:
                    first, second = (r["worker_ns"] for r in arms[arm])
                    times[name][arm] = first
                    self.assertEqual((result[arm]["first_ns"], result[arm]["second_ns"]), (first, second))

            def ratio(numerator, denominator):
                a, b = times["codebook/" + numerator], times["codebook/" + denominator]
                return {key: a[key] / b[key] for key in a}

            for build in study.codebook.BUILDS:
                for width in study.codebook.SIZES:
                    key = f"{build}/{width}"
                    self.assertEqual(inputs[key][cpu], ratio(key + "/global", key + "/local"))
            for compiler in ("gcc", "rust"):
                for width, order in study.codebook.SAMPLES:
                    sample = f"{width}/{order}"
                    self.assertEqual(methods[f"{compiler}/{sample}"][cpu],
                                     ratio(f"{compiler}-table/{sample}", f"{compiler}-tree/{sample}"))

    def test_later_decoder_runs_remain_separate_and_repeat_the_miss(self):
        for cpu in (1, 2, 5.0, True):
            with self.assertRaises(Invalid):
                study.recheck(cpu)
        self.assertEqual(study.RECHECK, replace(study.PANELS["codebook"], cpus=(5, 6)))
        for cpu in (5, 6):
            with self.assertRaises(Invalid):
                study.read("codebook", cpu)
            groups = study.recheck(cpu)
            self.assertEqual(groups.keys(), {s["name"] for s in study.cases("codebook")})
            local = groups["codebook/rust-tree/19/local"]
            wide = groups["codebook/rust-tree/19/global"]
            self.assertGreater(median(wide["native"]), 2 * median(local["native"]))
            for arm in study.CLIENTS:
                for a, b in zip(local[arm], wide[arm], strict=True):
                    self.assertLess(abs(a["worker_ns"] - b["worker_ns"]), a["worker_ns"] / 100)
                    self.assertEqual(b["locality"]["serial_pairs"], 0)

    def test_unfiltered_totals_and_settled_decisions(self):
        report = study.score()
        self.assertEqual(report.keys(), study.PANELS.keys())
        self.assertEqual(sum(result["launches"] for result in report.values()), 20_080)
        self.assertEqual(sum(map(sum, report["paired"]["repeats"]["correct_counts"])), 14_014)
        for key, result in report.items():
            panel = study.PANELS[key]
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            self.assertEqual(result["clients"], study.CLIENTS)
            self.assertEqual(result["registration"], panel.registration)
            self.assertEqual(result["authority"], "diagnostic_only")
            self.assertFalse(result["trusted_verdict_eligible"])
            if key == "paired":
                self.assertEqual(result["launches"], 15_712)
            else:
                cases = study.cases(key)
                self.assertEqual(result["launches"], 24 * len(cases))
                self.assertEqual(set(result["cases"]), {s["name"] for s in cases})
