"""Keep the installed Dispatch comparison independent of the earlier v15 receipts."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, trial_installed as installed, trial_package as package,
               trial_v15r1 as study, worker_clock)
from .device_votes import AC, TLE
from collect import Invalid


class WorkerCapture(TestCase):
    def test_update_transfer_preserves_all_earlier_schedules(self):
        self.assertEqual(study.GROUPS, (*study.ORIGINAL, *study.PROSPECTIVE, *study.BRANCHES,
                                       *study.XOR, *study.CHANGES, *study.KEYSLOTS, *study.UPDATES,
                                       *study.OPERANDS, *study.COMPUTE, *study.REUSE))
        for (native, metered), problems in ((study.UPDATES, {"rainfall", "credits"}),
                                            (study.OPERANDS, {"drift", "coverage"}),
                                            (study.COMPUTE, {"ballots", "rectsum"}),
                                            (study.REUSE, {"recency", "subsetweights"})):
            self.assertIn(native, study.NATIVE)
            self.assertNotIn(metered, study.NATIVE)
            rows = study.packets(native)
            self.assertEqual(study.packets(metered), rows)
            self.assertEqual(len(rows), 64)
            self.assertEqual({r["problem"] for r in rows}, problems)
            self.assertEqual(len({r["binary_sha256"] for r in rows}), 8)
            self.assertEqual(len({r["input_sha256"] for r in rows}), 16)
            self.assertEqual(len({digest for r in rows for digest in r["fixed"]}), 512)
            for cpu in (0, 2):
                self.assertEqual(study.schedule(native, cpu), rows)
                self.assertEqual(study.schedule(metered, cpu), installed.alternating(cpu, rows))

    def test_key_slots_keep_all_original_schedules_and_registration_counts(self):
        native, metered = study.KEYSLOTS
        self.assertIn(native, study.NATIVE)
        self.assertNotIn(metered, study.NATIVE)
        rows = study.packets(native)
        self.assertEqual(len(rows), 40)
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 4)
        self.assertEqual(len({r["input_sha256"] for r in rows}), 10)
        self.assertEqual(len({r["expected_sha256"] for r in rows}), 5)
        self.assertEqual(len({digest for r in rows for digest in r["fixed"]}), 320)
        for cpu in (0, 2):
            self.assertEqual(study.schedule(native, cpu), rows)
            self.assertEqual(study.schedule(metered, cpu), installed.alternating(cpu, rows))

    def test_new_change_panel_stays_out_of_the_original_comparison(self):
        native, metered = study.CHANGES
        self.assertTrue(set(study.CHANGES).isdisjoint(study.ORIGINAL))
        self.assertIn(native, study.NATIVE)
        self.assertNotIn(metered, study.NATIVE)
        rows = study.packets(native)
        self.assertEqual(len(rows), 72)
        self.assertEqual(len({s["binary_sha256"] for s in rows}), 12)
        self.assertEqual(len({s["input_sha256"] for s in rows}), 18)
        self.assertEqual(len({p for s in rows for p in s["fixed"]}), 576)
        for cpu in (0, 2):
            self.assertEqual(study.schedule(native, cpu), rows)
            self.assertEqual(study.schedule(metered, cpu), installed.alternating(cpu, rows))

    def test_new_panel_receipts_cover_every_request_in_both_orders(self):
        for groups, cases in ((study.CHANGES, 72), (study.KEYSLOTS, 40), (study.UPDATES, 64),
                              (study.OPERANDS, 64), (study.COMPUTE, 64), (study.REUSE, 64)):
            with self.subTest(groups=groups):
                records = list(study.captures(groups))
                self.assertEqual([(group, cpu) for group, cpu, _, _ in records],
                                 [(group, cpu) for group in groups for cpu in (0, 2)])
                trials = sum(len(pair["trials"]) for _, _, data, _ in records[:2] for pair in data["rows"])
                self.assertEqual(trials, cases * 8 * 6)
                for key, cpu, _, rows in records[2:]:
                    self.assertEqual(len(rows), cases * 2)
                    self.assertEqual([r["packet"] for r in rows], [s["packet"] for s in study.schedule(key, cpu)])

    def test_registered_methods_match_the_historical_and_later_schedules(self):
        for cpu in (0, 2):
            self.assertEqual(study.schedule("native", cpu), package.schedule("native", cpu))
            self.assertEqual(study.schedule("unseen", cpu), package.schedule("metered", cpu))
            for group in installed.GROUPS:
                self.assertEqual(study.schedule(group, cpu), installed.schedule(cpu, group))
        for group, cpu in (("other", 0), ("native", False), ("access", 2.0), ("unseen", 3)):
            with self.subTest(group=group, cpu=cpu), self.assertRaises(Invalid):
                study.schedule(group, cpu)

    def test_neither_installation_can_be_relabelled_as_the_other_server(self):
        old, new = package.read("metered", 0), study.read("unseen", 0)
        self.assertEqual(study.checked(new, "unseen", 0, set())[0]["packet"], new["rows"][0]["request_sha256"])
        with self.assertRaisesRegex(Invalid, "server"):
            study.checked(old, "unseen", 0, set())
        with self.assertRaisesRegex(Invalid, "worker build"):
            study.checked(dict(old, meta=new["meta"]), "unseen", 0, set())
        with self.assertRaisesRegex(Invalid, "worker build"):
            package.checked(dict(new, meta=old["meta"]), "metered", 0, set())
        # The host build can produce a valid diagnostic. The installation
        # used for this campaign must still match the registered GCC 14 build.
        report = new["rows"][0]["result"]["work_measurement"]
        report["installation"]["client_sha256"] = model.R1_HOST_CLIENT
        model.predict(report, model.read_model())
        with self.assertRaisesRegex(Invalid, "worker build"):
            study.checked(new, "unseen", 0, set())

    def test_reject_wrong_cpu_duplicate_stream_and_modified_archive(self):
        data = study.read("unseen", 2)
        with self.assertRaisesRegex(Invalid, "CPU"):
            study.checked(data, "unseen", 0, set())
        rows = data["rows"]
        rows[1]["sse_sha256"] = rows[0]["sse_sha256"]
        with self.assertRaisesRegex(Invalid, "reused"):
            study.checked(data, "unseen", 2, set())
        with patch.object(study.revision, "read", return_value=data), self.assertRaisesRegex(Invalid, "archive"):
            study.read("unseen", 2)
        with patch.dict(study.PINS, clear=True), self.assertRaisesRegex(Invalid, "incomplete"):
            study.measurements()


class Decisions(TestCase):
    def test_installed_counters_on_the_unchanged_historical_folds(self):
        history = study.score()["history"]
        cost = history["acquisition"]["v15r1"]
        self.assertEqual(cost["client"], model.R1_CLIENT)
        self.assertEqual(cost["receipts"], 6640)
        self.assertEqual(cost["metered_cpu_ns"], 751_908_770_000)
        self.assertEqual(cost["acquisition"]["both_ns"], cost["metered_cpu_ns"])
        cv = history["cross_validation"]
        frozen = history["frozen"]
        for pair, within in ((cv, (933, 1077)), (frozen, (958, 1096))):
            self.assertEqual(pair["v15"]["absolute"]["worker"], pair["v15r1"]["absolute"]["worker"])
            for client, n in zip(("v15", "v15r1"), within, strict=True):
                result = pair[client]
                self.assertEqual((result["cases"], result["completed"]), (1660, 1660))
                self.assertEqual(result["absolute"]["projected"]["within"]["130"], n)

        revised = cv["v15r1"]
        self.assertEqual(revised["order"]["agreed_125"]["projected"]["both"], 441)
        self.assertEqual(revised["method_ratios"]["projected"]["within"]["130"], 584)
        self.assertEqual(revised["repeat"]["within_one_percent"], 1634)
        for cpu, corrected in ((0, 183), (2, 184)):
            key = f"projected_cpu{cpu}"
            tally = revised["decisions"][key]
            self.assertEqual((tally["n"], tally["missed_timeouts"], tally["false_timeouts"]), (12894, 86, 128))
            submissions = revised["submissions"]["readings"][key]
            self.assertEqual((submissions["n"], submissions["correct"], submissions["separated"]), (1698, 1651, 51))
            delta = cv["changes"]["by_cpu"][cpu]
            self.assertEqual((delta["corrected"], delta["regressed"], delta["still_wrong"]), (corrected, 24, 190))
            self.assertEqual(sum(p.get(f"corrected_cpu{cpu}", 0) for p in cv["changes"]["changed_problems"].values()),
                             corrected)
        self.assertEqual(cv["prior_outliers"][0],
                         dict(problem="readcalls", label="gcc-byte/131089", cpu=2, target_x2=193_194_000,
                              v15_ns=2_412_875, v15r1_ns=84_270_957))
        self.assertEqual(revised["largest_errors"][0]["label"], "rust-trie/262144/wide")

    def test_later_cases_use_each_servers_votes_without_recalibrating(self):
        with patch.object(study.projection, "calibrate", side_effect=AssertionError("unexpected fit")):
            scores = study.score(unseen_only=True)
        self.assertFalse(scores["trusted_verdict_eligible"])
        self.assertNotIn("history", scores)
        self.assertEqual(scores["clock"], worker_clock.WORKER._asdict())
        for client, overlap in scores["deadline_overlap"].items():
            self.assertEqual((overlap["shared"], overlap["changed"], overlap["both_mixed"]), (551, 1, 4))
            for key, shared_correct, count in (("prior_native", 541, 10), ("unseen", 540, 11)):
                for cpu in ("cpu0", "cpu2"):
                    parts = overlap[key][cpu]
                    self.assertEqual(parts["shared"]["correct"], shared_correct)
                    self.assertEqual(parts["exclusive"]["n"], count)
                    decisions = scores[key]["frozen"][client]["decisions"]["projected_" + cpu]
                    for field in ("n", "correct", "missed_timeouts", "false_timeouts"):
                        self.assertEqual(parts["shared"][field] + parts["exclusive"][field], decisions[field])
        self.assertEqual(set(scores["deadline_overlap"]), {"v15", "v15r1"})
        for key, server, count, within, missed in (("unseen", study.SERVER, 562, (61, 65), 8),
                                                    ("prior_native", package.SERVER, 561, (57, 57), 10)):
            run = scores[key]
            self.assertEqual(run["native_server"], server)
            self.assertEqual(run["native_launches"], 3456)
            paired = run["frozen"]
            outliers = paired["prior_outliers"]
            self.assertEqual(len(outliers), 5)
            for old, new in zip(paired["v15"]["largest_errors"], outliers, strict=True):
                for column in ("problem", "label", "cpu", "target_x2"):
                    self.assertEqual(new[column], old[column])
                self.assertEqual(new["v15_ns"], old["projected"])
                self.assertGreater(new["v15r1_ns"], 0)
            for arm, expected in zip(("v15", "v15r1"), within, strict=True):
                self.assertEqual(run["acquisition"][arm]["receipts"], 288)
                self.assertEqual(paired[arm]["absolute"]["projected"]["within"]["130"], expected)
            for cpu in (0, 2):
                native = f"worker_cpu{cpu}"
                self.assertEqual(paired["v15"]["decisions"][native], paired["v15r1"]["decisions"][native])
                actual = paired["v15r1"]["decisions"][f"projected_cpu{cpu}"]
                self.assertEqual((actual["n"], actual["missed_timeouts"], actual["false_timeouts"]),
                                 (count, missed, 4))

    def test_references_must_use_the_same_deadlines(self):
        with self.assertRaisesRegex(Invalid, "grid"):
            package.compare_targets([], {}, dict(old={(0, 1): {}}, new={(0, 2): {}}))

    def test_outside_bands_keeps_exact_pass_and_requires_strict_timeout(self):
        # At 1.30x a prediction of 100 fits a limit of 130 even at
        # the high end. A prediction of 169 could still fit exactly.
        rows = [(100, 130, TLE), (101, 130, TLE), (169, 130, TLE), (170, 130, AC),
                (65, 130, AC), (260, 130, TLE), (261, 130, TLE)]
        counts = study.outside_bands(rows)
        self.assertEqual(counts["130"], dict(n=5, correct=3, missed_timeouts=1, false_timeouts=1))
        self.assertEqual(counts["200"], dict(n=2, correct=2, missed_timeouts=0, false_timeouts=0))

    def test_first_reading_only_and_strict_deadline_on_identical_later_votes(self):
        specs = [dict(problem="test", label=str(i)) for i in range(5)]
        # Disagreeing first native votes never set the target. The last
        # case still has a disagreement among the four later votes.
        cells = {(i, 1): dict(cpu0=[TLE, AC, AC], cpu2=[TLE, AC, AC]) for i in range(5)}
        cells[4, 1]["cpu2"][2] = TLE

        def runs(over):
            samples = {}
            for i in range(5):
                for cpu in (0, 2):
                    ns = 1_000_000 + int(i in over and cpu == 0)
                    samples["test", str(i), cpu] = [(ns, 0, 0, 0), (9_000_000, 0, 0, 0)]
            return dict(batch=dict(specs=specs, cells=cells, samples=samples))

        old, new = runs({0, 1, 4}), runs({1, 2})
        clocks = dict(batch=(None, worker_clock.Clock(1_000_000, 0, 0, 0, 0)))
        result = study.changes(old, new, clocks)
        self.assertEqual(result["by_cpu"][0], dict(corrected=1, regressed=1, still_wrong=1, still_correct=1))
        self.assertEqual(result["by_cpu"][2]["still_correct"], 4)
        self.assertEqual(result["changed_problems"], dict(test=dict(corrected_cpu0=1, regressed_cpu0=1)))
        self.assertEqual(result["outside_bands"]["v15r1"][0]["130"]["n"], 0)
        for key in ("cells", "specs"):
            changed = deepcopy(new)
            changed["batch"][key].clear()
            with self.subTest(key=key), self.assertRaisesRegex(Invalid, "targets"):
                study.changes(old, changed, clocks)
        with self.assertRaisesRegex(Invalid, "folds"):
            study.changes(old, new, {})
