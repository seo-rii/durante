"""Validate the build, case order and independent native votes for the two new problems."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_links_worker as study, trial_ready as worker
from collect import Invalid


class LinksWorker(TestCase):
    def test_installed_results_on_each_native_recording(self):
        report = study.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["server"], worker.SERVER)
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual((report["native_launches"], report["worker_receipts"], report["unique_streams"]),
                         (6144, 256, 6400))
        self.assertEqual(report["sources"], {k: {"wait_rusage": n} for k, n in
                                             (("native", 3072), ("repeat", 3072), ("metered", 256))})
        self.assertEqual(len(report["rows"]), 64)
        for phase, wrong, excluded in (("original", 4, 3), ("repeat", 6, 1), ("pooled", 4, 3)):
            counts = report["results"][phase]["submissions"]
            self.assertEqual(counts["excluded"], excluded)
            self.assertEqual(counts["correct_out_of_four"]["worker"], [wrong, 0, 0, 0, 57])
            self.assertEqual(counts["stable_errors"]["worker"]["false_timeouts"], 0)
        pooled = report["results"]["pooled"]
        self.assertEqual(pooled["input_limits"]["correct_out_of_four"]["worker"], [8, 1, 0, 0, 474])
        self.assertEqual(set(pooled["submissions"]["stable_errors"]["worker"]["by_problem"]), {"unlinking"})

    def test_original_native_receipts_cannot_supply_the_repeat(self):
        def duplicate(cpu, *, registration):
            return worker.read(registration.GROUPS[0], cpu)

        with patch.object(study, "read_repeat", duplicate), self.assertRaisesRegex(Invalid, "reused"):
            study.acquire(study.model.read_model())

    def test_join_inputs_and_submissions_keep_their_own_mixed_references(self):
        from . import trial_join_pairs

        report = study.score(registration=trial_join_pairs)
        self.assertEqual(report["unique_streams"], 6400)
        pooled = report["results"]["pooled"]
        for key, mixed, missed, right in (("input_limits", 29, 18, 465), ("submissions", 4, 6, 54)):
            counts = pooled[key]
            self.assertEqual(counts["excluded"], mixed)
            self.assertEqual(counts["correct_out_of_four"]["worker"], [missed, 0, 0, 0, right])
            self.assertEqual(counts["stable_errors"]["worker"]["false_timeouts"], 0)
        by_problem = pooled["submissions"]["stable_errors"]["worker"]["by_problem"]
        self.assertEqual({k: v["missed_timeouts"] for k, v in by_problem.items()},
                         {"batchjoin": 2, "bucketpairs": 4})

    def test_each_new_pair_rejects_the_previous_native_repeat(self):
        from . import (trial_badge_aisle, trial_depot_zone, trial_ids_steps, trial_join_pairs, trial_owner_span,
                       trial_price_flow, trial_stamp_queue)

        for fresh, prior in ((trial_ids_steps, trial_owner_span), (trial_join_pairs, trial_ids_steps),
                             (trial_price_flow, trial_join_pairs), (trial_depot_zone, trial_price_flow),
                             (trial_badge_aisle, trial_depot_zone), (trial_stamp_queue, trial_badge_aisle)):
            with self.subTest(group=fresh.GROUPS[1]):
                self.check_repeat(fresh, prior)

    def test_windows_exclude_the_control_and_bind_both_rounds_and_cpus(self):
        from . import (trial_badge_recordings, trial_badge_windows, trial_depot_recordings, trial_depot_windows,
                       trial_stamp_recordings, trial_stamp_windows)

        for plan, records in ((trial_depot_windows, trial_depot_recordings),
                              (trial_badge_windows, trial_badge_recordings),
                              (trial_stamp_windows, trial_stamp_recordings)):
            with self.subTest(plan=plan.__name__):
                self.check_windows(plan, records)

    def check_windows(self, plan, records):
        from . import revision, trial_ready_window_results as grid

        _, specs = plan.registered()
        seen = set()
        for phase in ("original", "repeat"):
            reference, sources = grid.capture(phase, specs, seen, reader=records.read)
            self.assertEqual(sources, {"wait_rusage": 1920})
            votes, native = reference
            self.assertEqual((len(votes), len(native)), (320, 64))
            limited, times = grid.select(reference, native.keys(), grid.LIMITS)
            self.assertEqual(len(limited), 256)
            self.assertEqual(times, native)
            self.assertNotIn(grid.CONTROL, {ms for _, ms in limited})
            with self.assertRaises(Invalid):
                grid.capture(phase, specs, seen.copy(), reader=records.read)
        self.assertEqual(len(seen), 3840)
        with patch.object(revision, "read", return_value=records.read("original", 0)):
            for phase, cpu in (("original", 2), ("repeat", 0), ("original", False), ("original", 0.0), ("extra", 0)):
                with self.subTest(phase=phase, cpu=cpu), self.assertRaises(Invalid):
                    records.read(phase, cpu)

    def check_repeat(self, fresh, prior):
        first = worker.read(fresh.GROUPS[0], 0)
        second = study.read_repeat(0, registration=fresh)
        seen = set()
        for data in (first, second):
            worker.checked(data, fresh.GROUPS[0], 0, seen)
        self.assertEqual(len(seen), 2 * 64 * 8 * 3)
        with self.assertRaisesRegex(Invalid, "reused"):
            worker.checked(first, fresh.GROUPS[0], 0, seen)
        earlier = study.read_repeat(0, registration=prior)
        with self.assertRaisesRegex(ValueError, "wrong accepted result"):
            worker.checked(earlier, fresh.GROUPS[0], 0, set())
        with patch.object(study.trial_counters.revision, "read", return_value=first), self.assertRaises(Invalid):
            study.read_repeat(0, registration=fresh)

    def test_repeat_cpu_and_digest_are_pinned(self):
        for cpu in (False, 2.0, 1):
            with self.assertRaises(Invalid):
                study.read_repeat(cpu)
        other = study.read_repeat(2)
        with patch.object(study.trial_counters.revision, "read", return_value=other), self.assertRaises(Invalid):
            study.read_repeat(0)
        with self.assertRaisesRegex(Invalid, "CPU"):
            worker.checked(other, "links-grid-native", 0, set())
