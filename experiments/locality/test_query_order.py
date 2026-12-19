"""Reconstruct query orders, shared inputs and the conditional-move ambiguity."""
from array import array
import struct
from unittest import TestCase

from experiments.locality import default_model as model, query_order as query, revision, transfer


class QueryOrder(TestCase):
    def test_permutations_preserve_queries_and_small_final_bucket(self):
        row = dict(keys=10, queries=69, seed=321, solver="cmov")

        def targets(order):
            raw = query.query_input(dict(row, order=order))
            self.assertEqual(struct.unpack("<QQ", raw[:16]), (10, 69))
            return list(array("I", raw[16:]))

        initial = targets("random")
        self.assertNotEqual(initial, sorted(initial))
        self.assertEqual(targets("sorted"), sorted(initial))
        self.assertEqual(targets("block32"), sorted(initial[:32]) + sorted(initial[32:64]) + sorted(initial[64:]))
        self.assertEqual(query.query_input(dict(row, solver="rust")), b"10 69 321\n")

    def test_registered_comparison_uses_the_same_table_and_checksum(self):
        rows = query.references()
        self.assertEqual(len(rows), 19)
        self.assertEqual(model.fingerprint(rows), query.REFERENCE)
        self.assertEqual(sum(len(r["gce_samples_ns"]) for r in rows), 152)
        for label in ("random", "sorted", "block32"):
            cmov, jcc = [row for row in rows if row["solver"] != "rust" and row["order"] == label]
            self.assertEqual(cmov["input_sha256"], jcc["input_sha256"])
            self.assertNotEqual(cmov["binary_sha256"], jcc["binary_sha256"])
        changed = [dict(r, expected_sha256="0" * 64) if r["case"] == "jcc_sorted" else r for r in rows]
        with self.assertRaisesRegex(ValueError, "checksum"):
            query.comparisons(changed, [1] * len(rows))

    def test_the_original_counters_cannot_resolve_both_endpoint_times(self):
        data = transfer.prior_capture(query)
        rows = revision.attach(data["reference"], data["measured"], source=data["meta"]["source"])
        random, ordered = rows[:2]
        self.assertEqual((random["case"], ordered["case"]), ("cmov_random", "cmov_sorted"))
        a, b = model.features(random), model.features(ordered)
        # The only two changes depend on a single extra page insertion.
        self.assertEqual({k for k in a if a[k] != b[k]}, {"regions", "region_fill_x1024"})
        self.assertEqual((a["regions"], b["regions"]), (1233, 1232))
        # Nonnegative linear prices preserve the inequality on every feature.
        self.assertTrue(all(1232 * v <= 1233 * b[k] for k, v in a.items()))
        # Even the most favorable native readings cannot both fit at 30%.
        fast = max(ordered["gce_samples_ns"])
        slow = min(random["gce_samples_ns"])
        self.assertGreater(7 * slow * 1232, 13 * fast * 1233)
