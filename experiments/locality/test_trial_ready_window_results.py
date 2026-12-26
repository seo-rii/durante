"""Score only the four intermediate deadlines and keep both recordings independent."""
from collections import Counter
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from . import trial_ready_window_results as study
from .device_votes import AC, TLE
from collect import Invalid


class ReadyWindowResults(TestCase):
    def test_both_panels_reuse_the_registered_estimates_and_exclude_controls(self):
        report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertTrue(report["development_only"])
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["server"], study.trial_ready.SERVER)
        self.assertEqual(report["installed"], study.model.R1_CLIENT)
        self.assertEqual(report["clients"], study.trial_gather_pairs.CLIENTS)
        self.assertEqual(report["model_sha256"], study.model.FROZEN_SHA256)
        self.assertEqual(report["requests"], study.plan.REQUESTS_SHA256)
        self.assertEqual(report["deadlines_ms"], (12, 20, 24, 28))
        self.assertEqual(report["control_ms"], 256)
        self.assertEqual((report["native_launches"], report["control_launches"]), (7680, 1536))
        self.assertEqual({k: sum(v.values()) for k, v in report["sources"].items()},
                         {"original": 3840, "repeat": 3840})
        groups = report["groups"]
        self.assertEqual(set(groups), {"links-grid", "routing-sum"})
        self.assertEqual(sum(g["prior_streams"] for g in groups.values()), 12800)
        self.assertEqual(report["unique_streams"], 20480)
        # Independently count the late inputs from the raw worker responses.
        # All but one settled submission at these deadlines timed out.
        for key, settled, missed, hit, inputs, wrong in (
                ("links-grid", 30, (16, 16, 11), 18, 239, (13, 0)),
                ("routing-sum", 29, (9, 7, 7), 22, 235, (7, 5))):
            pooled = groups[key]["results"]["pooled"]
            submissions = pooled["submissions"]
            self.assertEqual(submissions["excluded"], 32 - settled)
            for arm, misses in zip(("installed", "base", "plus"), missed, strict=True):
                self.assertEqual(submissions["correct_out_of_four"][arm], [misses, 0, 0, 0, settled - misses])
                self.assertEqual(submissions["stable_errors"][arm]["missed_timeouts"], misses)
            self.assertEqual([x["correct"] for x in submissions["first"]["native"]], [settled] * 2)
            matches = groups[key]["timeout_inputs"]["pooled"]
            self.assertEqual(matches["submission_timeouts"], missed[-1] + hit)
            self.assertEqual([x["confirmed"] for x in matches["clients"]["plus"]["runs"]], [hit] * 4)
            self.assertEqual(pooled["input_limits"]["excluded"], 256 - inputs)
            errors = pooled["input_limits"]["stable_errors"]["plus"]
            self.assertEqual((errors["missed_timeouts"], errors["false_timeouts"]), wrong)
        for registration in (study.trial_links_grid, study.trial_routing_sum):
            panel = groups[registration.GROUPS[1]]
            self.assertEqual((panel["cases"], panel["prior_streams"]), (64, 6400))
            self.assertEqual(panel["prior_registration"], registration.BATCH.registration)
            self.assertEqual(panel["direct_registration"], registration.DIRECT)
            self.assertEqual(tuple(panel["by_limit"]), report["deadlines_ms"])
            self.assertEqual(Counter(r["ms"] for r in panel["rows"]), {ms: 8 for ms in report["deadlines_ms"]})
            for drift in panel["control_change"].values():
                self.assertEqual((drift["inputs"], drift["censored"]), (64, 0))
            for phase in ("original", "repeat", "pooled"):
                self.assertEqual(panel["timeout_inputs"][phase]["submission_timeouts"],
                                 sum(r[phase] == TLE for r in panel["rows"]))
                for unit, size in (("input_limits", 256), ("submissions", 32)):
                    whole = panel["results"][phase][unit]
                    parts = [r[phase][unit] for r in panel["by_limit"].values()]
                    self.assertEqual(whole["excluded"], sum(p["excluded"] for p in parts))
                    for arm in ("installed", "base", "plus"):
                        counts = whole["correct_out_of_four"][arm]
                        pieces = [p["correct_out_of_four"][arm] for p in parts]
                        self.assertEqual(counts, [sum(column) for column in zip(*pieces, strict=True)])
                        self.assertEqual(sum(counts) + whole["excluded"], size)

    def test_independent_plan_uses_its_own_reader_and_estimates(self):
        source = SimpleNamespace(CLIENTS={"base": "a" * 64, "plus": "b" * 64})
        batch = SimpleNamespace(registration="c" * 64)
        registration = SimpleNamespace(BATCH=batch, DIRECT="d" * 64, GROUPS=("fresh-native", "fresh"))
        name = "example/gcc-method/input"
        specs = [dict(case=name, fixed=dict.fromkeys(study.plan.DEADLINES))]
        plan = SimpleNamespace(DEADLINES=study.plan.DEADLINES, BATCHES=(batch,), REQUESTS_SHA256="e" * 64,
                               registered=lambda: ({}, specs))
        reader = Mock(side_effect=lambda phase, cpu: (phase, cpu))
        times = {name: [10_000_000] * 4}

        def receipts(rows, recordings, *, seen, server):
            self.assertIs(rows, specs)
            self.assertEqual(server, study.trial_ready.SERVER)
            seen.update((recording, i) for recording in recordings for i in range(15))
            return {(name, ms): dict(cpu0=[AC] * 3, cpu2=[AC] * 3) for ms in plan.DEADLINES}, times

        def collect(*, source, registration, seen):
            seen.add("prior")
            data = dict(native=times, readings=dict(installed=times, base=times, plus=times), times={})
            direct = dict(clients=source.CLIENTS, registration=registration.DIRECT)
            meta = dict(server=study.trial_ready.SERVER, requests=registration.BATCH.registration, unique_streams=1)
            return {name}, data, direct, ({}, times), meta

        with patch.object(study.windows, "receipts", side_effect=receipts), \
             patch.object(study.trial_ready, "native_sources", return_value={"wait_rusage": 15}), \
             patch.object(study.trial_links_results, "collect", side_effect=collect):
            report = study.score(plan=plan, source=source, registrations=(registration,), reader=reader,
                                 development_only=False)
        self.assertEqual(reader.call_args_list, [call(p, c) for p in ("original", "repeat") for c in (0, 2)])
        self.assertFalse(report["development_only"])
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual((report["requests"], report["clients"]), (plan.REQUESTS_SHA256, source.CLIENTS))
        self.assertEqual(report["unique_streams"], 61)
        self.assertEqual(report["groups"]["fresh"]["direct_registration"], registration.DIRECT)

    def test_registration_order_and_deadlines_must_match(self):
        with self.assertRaisesRegex(Invalid, "registrations"):
            study.recordings(registrations=study.REGISTRATIONS[::-1])
        with patch.object(study.plan, "DEADLINES", (12, 20, 24, 29, 256)), self.assertRaisesRegex(Invalid, "deadlines"):
            study.recordings()
        with patch.object(study.plan, "registered", return_value=({}, [{"fixed": {12: "only"}}])), \
             self.assertRaisesRegex(Invalid, "request grid"):
            study.recordings()
        with self.assertRaisesRegex(Invalid, "development"):
            study.recordings(development_only=0)

    def test_crossed_recordings_and_duplicate_streams_are_rejected(self):
        for phase, cpu in (("pooled", 0), ("original", False), ("repeat", 2.0)):
            with self.assertRaises(Invalid):
                study.read(phase, cpu)
        first = study.read("original", 0)
        with patch.object(study.trial_counters.revision, "read", return_value=first):
            for phase, cpu in (("original", 2), ("repeat", 0)):
                with self.assertRaisesRegex(Invalid, "archive"):
                    study.read(phase, cpu)
        _, specs = study.plan.registered()
        stream = first["rows"][0]["trials"][0]["receipt"]["sse_sha256"]
        with patch.object(study, "read", return_value=first), self.assertRaisesRegex(Invalid, "reused"):
            study.capture("original", specs, {stream})

    def test_missing_votes_and_censored_controls_are_rejected(self):
        votes = {("a", 12): {}, ("b", 12): {}, ("a", 20): {}}
        times = {"a": [1] * 4, "b": [2] * 4}
        with self.assertRaisesRegex(Invalid, "incomplete"):
            study.select((votes, times), {"a", "b"}, [12, 20])
        with self.assertRaisesRegex(Invalid, "incomplete"):
            study.select((votes, {"a": times["a"]}), {"a", "b"}, [12])
        control = ({("a", 256): {}}, {"a": [1, 1, 1, None]})
        with patch.object(study, "read"), patch.object(study.windows, "receipts", return_value=control), \
             patch.object(study.trial_ready, "native_sources", return_value={"wait_rusage": 3}), \
             self.assertRaisesRegex(Invalid, "censored"):
            study.capture("repeat", [], set())
