"""Check active addresses, untouched qwords and matched small-ring crossovers."""
from collections import Counter
from copy import deepcopy
from struct import unpack
from unittest import TestCase

from experiments.locality import vector_ring as study, vector_sweep as sweep, vector_update
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    """Make a complete receipt with independently controlled timing ratios."""
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        words, stride, shift = spec["words"], spec["stride"], spec["shift"]
        ns = 1000 * words * stride * (1 << shift)
        row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                   cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            counts = study.geometry(words, stride, shift)
            work = {k: counts[k] for k in ("blocks", "branch_pairs", "addresses", "regions")}
            pressure = vector_update.pressure(counts, loads=2, depth=2, index=5, update=7, arm=arm)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=pressure,
                                   **work, **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class VectorRing(TestCase):
    def test_input_masks_and_every_output_word(self):
        cases = list(study.cases())
        self.assertEqual(study.model.fingerprint(cases),
                         "a403407c43c15b420f401fc82124dcbb455b32b43a3d27429325dad26ee2835b")
        digests = {s["input_sha256"] for s in cases}
        self.assertEqual(len(digests), 32)
        self.assertTrue(digests.isdisjoint(s["input_sha256"] for s in sweep.cases()))
        self.assertEqual(len({s["expected_sha256"] for s in cases}), 7)
        self.assertEqual(len({s["expected_sha256"] for s in cases if s["words"] == 1}), 1)
        seeds = tuple((i * 271 + 1) * (1 << 33) + i for i in range(4096))
        for spec in cases:
            words, stride, shift = spec["words"], spec["stride"], spec["shift"]
            self.assertEqual((spec["instructions"], spec["repeats"]), (201326615, 1 << shift))
            raw, result = study.fixture(words, stride, shift)
            values = unpack("<4096Q2Q3I", raw)
            mask = words * stride - 1
            self.assertEqual(values, (*seeds, 19, 9, mask, stride, shift))
            # Replay one full period of the countdown, including its split zero run.
            period = words << shift
            hits = Counter(((n >> shift) * stride) & mask for n in range(period, 0, -1))
            self.assertEqual(hits, dict.fromkeys(range(0, words * stride, stride), 1 << shift))
            updates = (1 << 24) // period
            expected = tuple(v + 10 * hits[i] * updates for i, v in enumerate(seeds))
            self.assertEqual(unpack("<4096Q", result), expected)

    def test_spacing_changes_pages_and_nearness_but_preserves_aliases(self):
        for words in study.WORDS:
            for shift in study.SHIFTS:
                packed, spaced = (study.geometry(words, stride, shift) for stride in study.STRIDES)
                self.assertEqual((packed["regions"], spaced["regions"]), (1, max(1, words // 2)))
                self.assertEqual(packed["same_updates"], spaced["same_updates"])
                self.assertEqual(packed["close_updates"], packed["addresses"] - 1)
                self.assertEqual(spaced["close_updates"], spaced["same_updates"])
                if words == 1:
                    self.assertEqual(packed, spaced)
                else:
                    self.assertGreater(packed["close_updates"], spaced["close_updates"])

    def test_matched_axes_and_counter_corruption(self):
        data = synthetic()
        results = study.score(data)
        self.assertEqual((results["inputs"], results["launches"]), (32, 576))
        for row, ratios in zip(results["cases"], results["comparisons"], strict=True):
            self.assertEqual(row["case"], ratios["case"])
            self.assertEqual(ratios["over_small"]["native"], row["words"])
            self.assertEqual(ratios["over_contiguous"]["native"], row["stride"])
            self.assertEqual(ratios["over_single"]["native"], row["repeats"])
            if row["words"] == 1:
                for arm in ("before", "current"):
                    self.assertEqual(ratios["over_contiguous"][arm], 1)
                    self.assertEqual(ratios["over_single"][arm], 1)
        for arm in ("before", "current"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == arm and row["case"] == "words-2-step-256-shift-0":
                    row["activity"]["pressure_x128"] += 1
            with self.assertRaisesRegex(ValueError, "unexpected .* vector update"):
                study.score(changed)

    def test_same_elf_and_prior_but_separate_inputs(self):
        meta, other = study.identity(), sweep.identity()
        self.assertNotEqual(meta["cases_sha256"], other["cases_sha256"])
        self.assertEqual(meta, dict(other, cases_sha256=meta["cases_sha256"]))
        self.assertEqual((meta["before_source"], meta["before"]),
                         (sweep.transfer.BEFORE_INDEXED, sweep.transfer.BEFORE_INDEXED_CLIENT))
        for changed in (other, dict(meta, current=meta["before"]), dict(meta, binary_sha256="0" * 64)):
            data = dict(meta=changed, model="test", kernel="test", cpu=0, rows=[])
            with self.assertRaisesRegex(ValueError, "different loop experiment"):
                study.score(data)
