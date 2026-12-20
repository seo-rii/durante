"""Keep the tree layout comparison outside all earlier batches and calibration data."""
from collections import defaultdict
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import (trial_branch_worker as study, trial_entry, trial_v15r1 as installed,
               trial_worker as worker, worker_clock)
from collect import Invalid


class BranchWorker(TestCase):
    def test_layouts_do_not_repeat_the_screen_or_an_earlier_worker_input(self):
        previous = trial_entry.cases()
        self.assertEqual(len(previous), 1964)
        specs = installed.packets("branches")
        self.assertEqual(len(specs), 24)
        self.assertEqual({r["problem"] for r in specs}, {"branch-layout"})
        binaries = {r["binary_sha256"] for r in specs}
        inputs = {r["input_sha256"] for r in specs}
        self.assertEqual((len(binaries), len(inputs)), (4, 6))
        self.assertTrue(binaries.isdisjoint(r["binary"] for r in previous))
        self.assertTrue(inputs.isdisjoint(r["stdin"] for r in previous))
        self.assertEqual(len({h for r in specs for h in r["fixed"]}), 24 * 8)
        for cpu in worker.CPUS:
            self.assertEqual(installed.schedule("branches-native", cpu), specs)
            order = installed.schedule("branches", cpu)
            self.assertEqual(len(order), 48)
            for i in range(0, 24, 2):
                pair = specs[i:i + 2]
                self.assertEqual(order[i:i + 2], pair if cpu == 0 else pair[::-1])
                self.assertEqual(order[i + 24:i + 26], pair[::-1] if cpu == 0 else pair)

    def test_swapped_schedules_duplicated_responses_and_substitution_are_rejected(self):
        for name in installed.BRANCHES:
            with self.subTest(group=name):
                data = installed.read(name, 0)
                seen = set()
                installed.checked(data, name, 0, seen)
                with self.assertRaisesRegex(Invalid, "reused"):
                    installed.checked(data, name, 0, seen)
                with self.assertRaisesRegex(Invalid, "CPU"):
                    installed.checked(data, name, 2, set())
                other = installed.read(name.replace("branches", "prospective"), 0)
                with self.assertRaises(Invalid):
                    installed.checked(other, name, 0, set())
                wrong = deepcopy(data)
                wrong["rows"][0], wrong["rows"][1] = wrong["rows"][1], wrong["rows"][0]
                with self.assertRaises(Invalid):
                    installed.checked(wrong, name, 0, set())
                with patch.object(installed.revision, "read", return_value=wrong), self.assertRaisesRegex(
                        Invalid, "archive"):
                    installed.read(name, 0)

    def test_first_receipt_and_each_later_repeat_use_the_frozen_worker_clock(self):
        native, measured, reports = study.measurements()
        self.assertEqual((len(native), len(reports)), (2, 96))
        group, cost = study.paired()
        frozen = study.model.read_model()
        self.assertEqual(cost["receipts"], len(reports))
        for cpu in worker.CPUS:
            by_packet = defaultdict(list)
            for row in measured[cpu]:
                by_packet[row["packet"]].append(row)
            self.assertEqual(len(by_packet), 24)
            for spec in group["specs"]:
                pair = by_packet[spec["packet"]]
                self.assertEqual(len(pair), 2)
                samples = group["samples"][spec["problem"], spec["label"], cpu]
                for row, sample in zip(pair, samples, strict=True):
                    features = study.model.features(row)
                    raw = study.model.estimate_ns(features, frozen)
                    self.assertEqual(worker_clock.WORKER.project(*sample, ticks=study.model.TICKS),
                                     worker_clock.WORKER(raw, features, frozen))

    def test_votes_and_decisions_stay_separate_from_the_earlier_suite(self):
        with patch.object(study.trial_projection, "fit", side_effect=AssertionError("unexpected fit")):
            report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["native_launches"], 24 * 8 * 3 * 2)
        self.assertEqual(report["cases"], 24)
        self.assertEqual(report["completed"], 24)
        self.assertEqual(report["cost"]["receipts"], 96)
        self.assertEqual(report["cost"]["acquisition"]["completed"], 48)
        self.assertEqual(report["absolute"]["projected"]["within"]["130"], 13)
        self.assertEqual(report["clock"], worker_clock.WORKER._asdict())
        self.assertEqual(report["client"], study.model.R1_CLIENT)
        for cpu in worker.CPUS:
            counts = report["decisions"][f"projected_cpu{cpu}"]
            self.assertEqual(counts["n"], report["decisions"][f"worker_cpu{cpu}"]["n"])
            self.assertEqual((counts["n"], counts["correct"], counts["missed_timeouts"],
                              counts["false_timeouts"]), (185, 178, 5, 2))
