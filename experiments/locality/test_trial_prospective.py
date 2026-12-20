"""Keep the prospective programs, native votes and installed worker predictions aligned."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import trial_prospective as study, trial_v15r1 as installed, worker_clock
from collect import Invalid


class Prospective(TestCase):
    def test_all_problems_and_executables_are_new(self):
        self.assertEqual(study.registrations(), dict(problems=64, executables=256))
        with patch.dict(study.BATCHES, repeated=installed.FRESH):
            with self.assertRaisesRegex(Invalid, "repeated problem"):
                study.registrations()
        old = study.package.BATCH.panels[0].STUDY.plan()
        with patch.object(type(installed.FRESH.panels[0].STUDY), "plan", return_value=old):
            with self.assertRaisesRegex(Invalid, "repeated executable"):
                study.registrations()

    def test_independent_inputs_and_alternating_repeats(self):
        specs = installed.packets("prospective")
        self.assertEqual({s["problem"] for s in specs}, {"runlength", "districts", "hullarea"})
        self.assertEqual(len(specs), 72)
        self.assertEqual(len({s["binary_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["input_sha256"] for s in specs}), 18)
        self.assertEqual(len({x for s in specs for x in s["fixed"]}), 72 * 8)
        for cpu in study.worker.CPUS:
            self.assertEqual(installed.schedule("prospective-native", cpu), specs)
            meter = installed.schedule("prospective", cpu)
            self.assertEqual(len(meter), 144)
            for i in range(0, len(specs), 2):
                pair = specs[i:i + 2]
                self.assertEqual(meter[i:i + 2], pair if cpu == 0 else pair[::-1])
                self.assertEqual(meter[i + 72:i + 74], pair[::-1] if cpu == 0 else pair)

    def test_same_server_cannot_substitute_another_input_or_duplicate_a_response(self):
        for group, previous in zip(installed.PROSPECTIVE, installed.LATER, strict=True):
            with self.subTest(group=group), self.assertRaisesRegex(
                    ValueError, "wrong accepted result|different metered requests"):
                installed.checked(installed.read(previous, 0), group, 0, set())
        data = installed.read("prospective", 0)
        with self.assertRaisesRegex(Invalid, "CPU"):
            installed.checked(data, "prospective", 2, set())
        wrong = deepcopy(data)
        wrong["rows"][0], wrong["rows"][1] = wrong["rows"][1], wrong["rows"][0]
        with self.assertRaisesRegex(Invalid, "order"):
            installed.checked(wrong, "prospective", 0, set())
        seen = set()
        installed.checked(data, "prospective", 0, seen)
        with self.assertRaisesRegex(Invalid, "reused"):
            installed.checked(data, "prospective", 0, seen)
        with patch.object(installed.revision, "read", return_value=wrong), self.assertRaisesRegex(Invalid, "archive"):
            installed.read("prospective", 0)

    def test_first_report_is_the_only_input_for_both_clocks(self):
        groups, measured, frozen = study.measurements()
        old, new, _ = study.trial_sparse.align({"new": groups["prospective"]}, measured["prospective"], frozen)
        for cpu in study.worker.CPUS:
            seen = {}
            for row in measured["prospective"][cpu]:
                seen.setdefault(row["packet"], []).append(row)
            self.assertEqual(len(seen), 72)
            for spec in old["new"]["specs"]:
                index = (spec["problem"], spec["label"], cpu)
                first, second = seen[spec["packet"]]
                for i, row in enumerate((first, second)):
                    work = study.model.features(row)
                    raw = study.model.estimate_ns(work, frozen)
                    for grouped, clock in ((old, worker_clock.WORKER), (new, study.trial_sparse.SPARSE)):
                        sample = grouped["new"]["samples"][index][i]
                        self.assertEqual(clock.project(*sample, ticks=study.model.TICKS), clock(raw, work, frozen))

    def test_both_transfer_groups_keep_the_frozen_costs_and_their_own_votes(self):
        with patch.object(study.trial_sparse, "fit", side_effect=AssertionError("unexpected calibration")):
            data = study.score()
        self.assertFalse(data["trusted_verdict_eligible"])
        self.assertEqual(data["authority"], "diagnostic_only")
        self.assertEqual(data["worker"], worker_clock.WORKER._asdict())
        self.assertEqual(data["sparse"], study.trial_sparse.SPARSE._asdict())
        for key, settled, missed, false in (("unseen", 562, 8, 4), ("prospective", 558, 6, 3)):
            result = data[key]
            self.assertEqual(result["cost"]["receipts"], 288)
            self.assertEqual(result["worker"]["absolute"]["worker"], result["sparse"]["absolute"]["worker"])
            self.assertEqual(set(result["changes"]["by_cpu"]), set(study.worker.CPUS))
            for name in ("worker", "sparse"):
                self.assertEqual(result[name]["cases"], 72)
                for cpu, change in result["changes"]["by_cpu"].items():
                    stats = result[name]["decisions"][f"projected_cpu{cpu}"]
                    self.assertEqual((stats["n"], stats["missed_timeouts"], stats["false_timeouts"]),
                                     (settled, missed, false))
                    self.assertEqual(change, dict(corrected=0, regressed=0, still_wrong=missed + false,
                                                  still_correct=settled - missed - false))
