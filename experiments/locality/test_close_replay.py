"""Stress both eligible worker paths without adding any new native labels."""
from copy import deepcopy
from unittest import TestCase, mock

from . import close_replay as study


class CloseDecisions(TestCase):
    def test_inclusive_time_and_relative_boundaries(self):
        def selected(timeout, ms, estimate):
            return study.close(dict(limit_ms=ms, native_timeout=timeout, estimates_ns=[estimate]))

        self.assertTrue(selected(False, 10, 9_000_001))
        self.assertFalse(selected(False, 10, 9_000_000))
        self.assertTrue(selected(True, 10, 11_000_000))
        self.assertFalse(selected(True, 10, 11_000_001))
        self.assertFalse(selected(False, 105, 100_000_000))
        self.assertTrue(selected(False, 105, 100_000_001))
        self.assertTrue(selected(True, 95, 100_000_000))
        self.assertFalse(selected(True, 95, 100_000_001))
        # One susceptible layout registers the pair for every new repeat.
        self.assertTrue(study.close(dict(limit_ms=36, native_timeout=True,
                                         estimates_ns=[40_000_000, 36_000_001, 41_000_000])))
        self.assertEqual(study.slack(dict(limit_ms=36, native_timeout=True), 36_000_000), -1)
        self.assertEqual(study.slack(dict(limit_ms=36, native_timeout=False), 36_000_000), 0)

    def test_positions_and_launch_order_are_balanced(self):
        n = 13
        pairs = list(study.worker.close_plan(n))
        self.assertEqual(len(pairs), 4 * n * n)
        order = set()
        for turn in range(2 * n):
            group = pairs[2 * n * turn:2 * n * (turn + 1)]
            self.assertEqual({i for i, _ in group[::2]}, set(range(n)))
            for position, ((i, first), other) in enumerate(zip(group[::2], group[1::2], strict=True)):
                self.assertEqual(other, (i, not first))
                order.add((position, i, first))
        self.assertEqual(len(order), 2 * n * n)


class CloseWorker(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study.revision.read(study.ARCHIVE)
        cls.rows = study.registration()

    def test_same_limits_under_both_worker_paths(self):
        self.assertEqual(study.model.fingerprint(self.data), "10b0ddbc5960257e2f745b70d327fa74f3e670353d50997ec565cf9dc41dfb25")
        with mock.patch.object(study, "registration", return_value=self.rows):
            result = study.score(self.data)
        self.assertEqual(result["limits"], dict(timeout=5, finish=8))
        self.assertEqual((result["pairs"], result["requests"]), (13, 676))
        for label, errors, changed, slack in (("direct", 0, 0, 115_653), ("automatic", 0, 0, 114_240)):
            run = result[label]
            self.assertEqual(run["measurements"], 338)
            self.assertEqual((run["errors"], run["changed_cases"], run["min_slack_ns"]), (errors, changed, slack))
            self.assertEqual({v["n"] for v in run["cases"]}, {26})

    def test_receipts_cannot_be_swapped_or_reused(self):
        rows = self.data["rows"]
        with mock.patch.object(study, "registration", return_value=self.rows):
            with self.assertRaisesRegex(ValueError, "requests or order"):
                study.score(dict(self.data, rows=[rows[1], rows[0], *rows[2:]]))
            with self.assertRaisesRegex(ValueError, "worker stream"):
                duplicate = dict(rows[1], sse_sha256=rows[0]["sse_sha256"])
                study.score(dict(self.data, rows=[rows[0], duplicate, *rows[2:]]))
            for edit in ("wrong output", "unverified observation", "wrong source", "wrong client"):
                pair = deepcopy(rows[:2])
                native = pair[0]["result"]
                if edit == "wrong output":
                    pair[1]["stdout_sha256"] = "0" * 64
                elif edit == "unverified observation":
                    native["work_measurement_observation"]["output_check"] = "expected_output"
                elif edit == "wrong source":
                    native["cpu_accounting"]["selected_source"] = "elapsed"
                else:
                    native["work_measurement_observation"]["report"]["installation"]["client_sha256"] = "0" * 64
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    study.score(dict(self.data, rows=pair + rows[2:]))
