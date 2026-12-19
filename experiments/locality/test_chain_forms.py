"""Replay a controlled change in the compiler's choice of address register."""
from collections import Counter
import gzip
import json
import struct
import unittest

from experiments.locality import chain_forms as forms


class ChainForms(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(gzip.decompress(forms.ARCHIVE.read_bytes()))
        self.model = forms.model.read_model()

    def test_matched_work_and_output_oracle(self):
        self.assertEqual(forms.INSTRUCTIONS, 127_926_298)
        self.assertEqual(Counter(row["mode"] for row in self.data["rows"]),
                         {"native": 30, "plain": 30, "clock": 30})
        # Use the simple recurrence rather than the producer's squaring method.
        at = 0
        for _ in range(forms.STEPS):
            at = (0x9e3779c1 * at + 0x6a09e621) % (1 << max(forms.WIDTHS))
        for bits in forms.WIDTHS:
            for form in forms.FORMS:
                value = 0 if form == "reset" else at % (1 << bits)
                self.assertEqual(forms.expected(bits, form), struct.pack("<I", value))

    def test_frozen_client_loses_masked_and_copied_chains(self):
        # This characterizes the archived engine only. It is a limitation
        # to remove when qualifying a later engine, not a protocol invariant.
        summary = forms.score(self.data, self.model)
        for bits in forms.WIDTHS:
            size = str(4 << bits)
            original = summary["direct"][size]
            self.assertGreater(original["serial_far"], 2000)
            self.assertEqual(original["serial_pairs"], original["serial_far"])
            for name in ("mask", "copy", "mask_copy"):
                transformed = summary[name][size]
                self.assertEqual(transformed["addresses"], original["addresses"])
                self.assertEqual(transformed["regions"], original["regions"])
                self.assertEqual(transformed["serial_pairs"], 0)
            self.assertEqual(summary["reset"][size]["regions"], 1)
            self.assertEqual(summary["reset"][size]["serial_pairs"], 0)
            self.assertTrue(all(case[size]["parallel_pairs"] == 0 for case in summary.values()))

    def test_missing_or_unmatched_trial_is_rejected(self):
        original = self.data["rows"][1]
        for change in ({"instructions": forms.INSTRUCTIONS + 1}, {"mode": "clock"}, {"arm": "v14"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.data["rows"][1] = original | change
                forms.score(self.data, self.model)
        self.data["rows"][1] = original
        self.data["rows"].pop()
        with self.assertRaises(ValueError):
            forms.score(self.data, self.model)
