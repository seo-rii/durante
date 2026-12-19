"""Verify qword results, adjacent-visit evidence and crossed timings."""
from copy import deepcopy
from struct import unpack
from unittest import TestCase

from experiments.locality import revision, vector_sweep as study


class Sweep(TestCase):
    def test_one_binary_fixed_work_and_unmodified_suffix(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "e532d0c82e6b10e94a4c475e930a8ce532f5740ab3b477910f91331c19086a9c")
        self.assertEqual(len({t["input_sha256"] for t in specs}), 32)
        self.assertEqual(len({t["expected_sha256"] for t in specs}), 2)
        for row in specs:
            words, stride, shift = row["words"], row["stride"], row["shift"]
            self.assertEqual(row["instructions"], 201326615)
            raw, result = study.fixture(words, stride, shift)
            seeds = unpack("<4096Q2Q3I", raw)
            self.assertEqual(seeds[-5:], (19, 9, words - 1, stride, shift))
            self.assertEqual({(stride * i) & (words - 1) for i in range(words)}, set(range(words)))
            counts = unpack("<4096Q", result)
            self.assertEqual(sum(counts) - sum(seeds[:4096]), 10 * (1 << 24))
            self.assertEqual({counts[i] - seeds[i] for i in range(words)}, {10 * (1 << 24) // words})
            self.assertEqual(counts[words:], seeds[words:4096])

    def test_adjacent_visits_disambiguate_large_steps(self):
        counts = [study.geometry(x["words"], x["stride"], x["shift"]) for x in study.cases()]
        self.assertEqual(study.model.fingerprint(counts),
                         "741c277d61d1fdbd34983257c632c975bd84701a8785e891c9424e10642ef987")
        self.assertEqual({(t["blocks"], t["branch_pairs"], t["addresses"]) for t in counts},
                         {(49155, 49152, 28686)})
        single, repeated = (study.geometry(4096, 47, k) for k in (0, 7))
        for row in (single, repeated):
            self.assertEqual((row["same_updates"], row["regions"]), (0, 8))
        self.assertEqual((single["close_updates"], repeated["close_updates"]), (19, 0))
        self.assertEqual((single["stationary_updates"], repeated["stationary_updates"]), (0, 18336))

    def test_matched_arms_and_inconsistent_counter(self):
        data = revision.read(study.ARCHIVE)
        results = study.score(data)
        self.assertEqual((results["inputs"], results["launches"]), (32, 576))
        for row, comparison in zip(results["cases"], results["comparisons"], strict=True):
            self.assertEqual(row["case"], comparison["case"])
            for k, default in (("over_single", row["shift"] == 0), ("over_small", row["words"] == 128),
                               ("over_contiguous", row["stride"] == 1)):
                if default:
                    self.assertEqual(comparison[k], dict(native=1, before=1, current=1))
        for arm in ("before", "current"):
            # Alter every repeat to make the corruption invisible to the stability check.
            altered = deepcopy(data)
            for row in altered["rows"]:
                if row["case"] == "words-4096-step-47-shift-7" and row["variant"] == arm:
                    row["activity"]["pressure_x128"] += 1
            with self.assertRaisesRegex(ValueError, "unexpected .* vector update"):
                study.score(altered)
