"""Host-only reconstruction and contrasts for the seven Milan assembly controls."""
from struct import Struct
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import divide_controls as controls, revision, transfer
from experiments.locality.archive_panel import digest


class DivideControls(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = controls.references()

    def test_registered_native_receipts_and_signed_contrasts(self):
        self.assertEqual(len(self.rows), 7)
        self.assertEqual(len({r["binary_sha256"] for r in self.rows}), 5)
        self.assertEqual(len({r["input_sha256"] for r in self.rows}), 3)
        self.assertEqual(sum(len(r["gce_samples_ns"]) for r in self.rows), 56)
        predictions = [10, 20, 30, 60, 22, 40, 19]
        result = controls.comparisons(self.rows, predictions)
        self.assertEqual({k: v["estimated_delta_ns"] for k, v in result.items()}, dict(
            dividend_dependency=10, divisor_dependency=20, divisor_vs_dividend=10,
            order_remainder=38, order_counted=21, control_original=20, control_grouped=3, interaction=17))
        self.assertEqual(result["interaction"]["native_delta_ns"], 18_601_500)
        self.assertEqual(result["interaction"]["native_range_ns"], [17_605_000, 19_283_000])
        self.assertEqual(result["divisor_vs_dividend"]["native_range_ns"], [-711_000, 670_000])
        self.assertEqual(controls.comparisons(self.rows[::-1], predictions[::-1]), result)

    def test_exit_dependency_was_invisible_at_equal_work(self):
        current = revision.read(controls.ARCHIVE)
        self.assertEqual(transfer.identical_features(revision.attach(self.rows, current["measured"])), [])
        data = transfer.prior_capture(controls)
        rows = revision.attach(self.rows, data["measured"], source=data["meta"]["source"])
        self.assertEqual(transfer.identical_features(rows), [
            dict(features=32, fast="loop_counted_original", slow="loop_remainder_original",
                 fastest_slow_ns=38_260_000, slowest_fast_ns=20_227_000,
                 minimum_worst_error_pct=30.8325, incompatible_30pct=True)])
        # Equality at 30% still admits one common prediction. Overlapping
        # sample ranges alone do not prove an irreducible error.
        counted, remainder = [next(r for r in rows if r["case"] == f"loop_{name}_original")
                              for name in ("counted", "remainder")]
        tied = [dict(counted, gce_samples_ns=[6, 7]), dict(remainder, gce_samples_ns=[13, 14])]
        same, = transfer.identical_features(tied)
        self.assertFalse(same["incompatible_30pct"])
        self.assertEqual(same["minimum_worst_error_pct"], 30)
        self.assertEqual(transfer.identical_features([*tied, dict(counted, gce_samples_ns=[1, 15])]), [same])
        self.assertEqual(transfer.identical_features([tied[0], dict(remainder, gce_samples_ns=[7, 8])]), [])

    def test_reject_unmatched_control_or_missing_prediction(self):
        for field in ("binary_sha256", "input_sha256", "expected_sha256"):
            changed = [dict(r, **{field: "other"}) if r["case"] == "loop_counted_original" else r
                       for r in self.rows]
            with self.subTest(field=field), self.assertRaises(ValueError):
                controls.comparisons(changed, [1] * 7)
        with self.assertRaises(ValueError):
            controls.comparisons(self.rows, [1] * 6)
        with self.assertRaises(ValueError):
            list(controls.inputs(self.rows[::-1], None))

    def test_small_stream_replays_every_remainder_and_stable_length_order(self):
        tables = controls.tables(4, 5, 67 * 12)
        record = Struct("<III")
        pairs = [(1351845, 336141829, 17), (1325210049, 1432677187, 12),
                 (1234782181, 1306475959, 19), (1733859555, 2094324449, 19)]
        self.assertEqual(list(record.iter_unpack(tables["loop_original.bin"])), pairs)
        self.assertEqual(list(record.iter_unpack(tables["loop_grouped.bin"])), [pairs[1], pairs[0], *pairs[2:]])
        stream = record.iter_unpack(tables["stream.bin"])
        previous = 0
        for x, y, steps in pairs:
            for _ in range(steps):
                self.assertEqual(next(stream), (x, y, previous))
                x, y = y, x % y
                previous = y
            self.assertEqual(y, 0)
        self.assertEqual(list(stream), [])

    def test_three_stream_programs_share_one_read_only_buffer(self):
        tables = controls.tables(4, 5, 67 * 12)
        rows = [dict(r, pairs=4, seed=5, input_size=len(tables[r["input_file"]]),
                     input_sha256=digest(tables[r["input_file"]])) for r in self.rows]
        with patch.object(controls, "REFERENCE", controls.model.fingerprint(rows)):
            inputs = list(controls.inputs(rows, None))
        for row, binary, data in inputs:
            self.assertEqual(digest(binary), row["binary_sha256"])
            self.assertEqual(digest(data), row["input_sha256"])
            self.assertTrue(memoryview(data).readonly)
        self.assertIs(inputs[0][2], inputs[1][2])
        self.assertIs(inputs[1][2], inputs[2][2])
        self.assertIs(inputs[3][2], inputs[5][2])
        self.assertIs(inputs[4][2], inputs[6][2])
