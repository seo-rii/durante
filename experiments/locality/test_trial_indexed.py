"""Reproduce the paired client comparison and its independent assembly control."""
from collections import Counter
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch

from . import page_marks, trial_counters, trial_indexed as study
from collect import Invalid


class Indexed(TestCase):
    def test_only_fresh_sparse_memory_arithmetic_changes_the_control(self):
        result = page_marks.STUDY.registered_score()
        self.assertEqual(result["launches"], 384)
        self.assertEqual(page_marks.STUDY.clients, study.CLIENTS)
        for args in page_marks.SAMPLES:
            key = "page_marks/" + page_marks.label(*args)
            base, plus = (result["arms"][arm]["timings"][key] for arm in study.CLIENTS)
            for old, new in zip(base, plus, strict=True):
                self.assertEqual(old["work"], new["work"])
                self.assertEqual(old["references"], new["references"])
                if args[1:] == ("sparse", "fresh", "memory"):
                    self.assertEqual(old["first"]["load_delay_x4"], 0)
                    self.assertGreater(new["first"]["load_delay_x4"], 90_000)
                    self.assertGreater(min(new["estimates"]), 4 * max(old["estimates"]))
                else:
                    self.assertEqual(new["estimates"], old["estimates"], key)

    def test_reject_wrong_cpu_unregistered_clients_and_extra_problems(self):
        runs = study.read(0)
        with patch.object(study.revision, "read", return_value=runs), self.assertRaises(Invalid):
            study.read(2)
        changed = dict(runs, extra=runs["colors"])
        with patch.object(study.revision, "read", return_value=changed), \
             patch.dict(study.PINS, {0: study.model.fingerprint(changed)}), self.assertRaises(Invalid):
            study.read(0)
        changed = deepcopy(runs["colors"])
        changed["meta"]["clients"]["plus"] = study.trial.CONTROL
        panel = dict(study.studies())["colors"]
        with self.assertRaisesRegex(Invalid, "guard protocol"):
            panel.checked(changed, 0, panel.plan(), study.model.read_model())

    def test_counter_export_preserves_both_repeats_and_omits_native_runs(self):
        batches = list(trial_counters.batches("indexed"))
        self.assertEqual(len(batches), 22)
        self.assertEqual(sum(len(rows) for _, rows in batches), 1696)
        for label, rows in batches:
            counts = Counter((r["case"], r["arm"]) for r in rows)
            self.assertEqual(set(counts.values()), {2}, label)
            self.assertEqual({k for _, k in counts}, set(study.CLIENTS))

    def test_same_votes_and_worker_conversion_on_both_clients(self):
        report = study.score()
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["launches"], 4704)
        total = report["total"]
        self.assertEqual((total["cases"], total["completed"]), (196, 196))
        self.assertEqual(len(report["readings"]), 196)
        order = total["agreed_125"]
        self.assertEqual((order["n"], order["base"]["both"], order["plus"]["both"]), (60, 57, 59))
        for clock, hits, matches, winners in (("base", 60, (1429, 1429), 81),
                                               ("plus", 62, (1435, 1434), 84),
                                               ("base_projected", 128, (1459, 1459), 73),
                                               ("plus_projected", 131, (1463, 1463), 76)):
            self.assertEqual(total["absolute"][clock]["within"]["130"], hits)
            for cpu, n in zip(study.trial.CPUS, matches, strict=True):
                results = total["decisions"][f"{clock}_cpu{cpu}"]
                self.assertEqual((results["n"], results["correct"]), (1501, n))
                self.assertEqual((results["separated"], results["winners"]), (102, winners))
        for n in (32768, 262144):
            a, b = (report["readings"][f"colors/rust-{method}/{n}/dispersed"]
                    for method in ("histogram", "merge"))
            for table, merge in zip(a, b, strict=True):
                self.assertGreater(table["target_x2"], merge["target_x2"])
                self.assertLess(table["base"], merge["base"])
                self.assertGreater(table["plus"], merge["plus"])
