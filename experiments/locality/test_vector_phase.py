"""Check destination switches, complete qword outputs and matched phase crossovers."""
from collections import Counter
from copy import deepcopy
from struct import unpack
from unittest import TestCase

from experiments.locality import vector_phase as study, vector_update
from experiments.locality.test_fixtures import activity_v2
from locality_client import sample_positions


def synthetic():
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        words, chunk, first = spec["words"], spec["chunk"], spec["first"]
        ns = words * chunk * (1 if first == "fixed" else 2)
        row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                   cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            counts = study.geometry(words, chunk, first)
            work = {k: counts[k] for k in ("blocks", "branch_pairs", "addresses", "regions")}
            if arm == "before":
                # One setup charge, then each update adds an independent
                # rounded cost on the exact and nearby observations.
                pressure = (26 + 16 * 32823 + 91 * 28626 + 603 * counts["close_updates"]
                            + 220 * counts["same_updates"])
            else:
                pressure = vector_update.pressure(counts, loads=2, depth=2, index=8, update=7, arm=arm)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=pressure,
                                   **work, **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class VectorPhase(TestCase):
    def test_all_inputs_full_outputs_and_switch_boundaries(self):
        cases = list(study.cases())
        self.assertEqual(study.model.fingerprint(cases),
                         "a5c8daf61aba295ebc693362d967ac3a2001ca7400b80f92e5cfed3619093113")
        self.assertEqual(len({s["input_sha256"] for s in cases}), 16)
        self.assertEqual(len({s["expected_sha256"] for s in cases}), 2)
        seeds = tuple((i * 271 + 1) * (1 << 33) + i for i in range(513))
        for spec in cases:
            words, chunk, first = spec["words"], spec["chunk"], spec["first"]
            self.assertEqual((spec["instructions"], spec["phases"]), (251658264, (1 << 24) // chunk))
            raw, expected = study.fixture(words, chunk, first)
            values = unpack("<513Q2Q3I", raw)
            mask, bit, flip = values[-3:]
            self.assertEqual(values, (*seeds, 19, 9, words - 1, chunk, chunk if first == "ring" else 0))
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            self.assertEqual(study.benchmark.sha(expected), spec["expected_sha256"])
            # Replay the bit test on both sides of every switch and
            # both ends of each group of words in the first ring.
            for start in range(0, 1 << 24, chunk):
                for rel in (0, 1, words - 1, words, chunk - 1):
                    visit = start + rel
                    counter = (1 << 24) - 1 - visit
                    index = 512 if (counter ^ flip) & bit else counter & mask
                    self.assertEqual(study.offset(visit, words, chunk, first), 8 * index)
            # Each low-bit group in the ring occurs equally often.
            # Include the unused gap between word one and the next page.
            hits = Counter(i & mask for i in range(511, -1, -1))
            hits[512] = 512
            answer = tuple(v + 10 * hits[i] * (1 << 14) for i, v in enumerate(seeds))
            self.assertEqual(unpack("<513Q", expected), answer)

    def test_independent_sampled_addresses_and_branch_pairs(self):
        targets = list(sample_positions(251658264))
        self.assertEqual((targets[0], targets[-1], len(targets)), (0, 251656905, 61450))
        # The first five instructions execute through read. All other
        # targets sample one of two distinct conditional sites. Each
        # site sees a constant successor and loses just its first pair.
        updates = []
        for target in targets[1:]:
            visit, slot = divmod(target - 15, 15)
            if slot >= 8:
                updates.append((1 << 24) - 1 - visit)
        self.assertEqual(len(updates), 28626)
        self.assertGreater(min(updates), 0)
        for spec in study.cases():
            key = spec["words"], spec["chunk"], spec["first"]
            raw, _ = study.fixture(*key)
            mask, bit, flip = unpack("<513Q2Q3I", raw)[-3:]
            indices = [512 if (v ^ flip) & bit else v & mask for v in updates]
            counts = study.geometry(*key)
            self.assertEqual({v // 512 for v in indices}, {0, 1})
            self.assertEqual((counts["blocks"], counts["branch_pairs"], counts["addresses"], counts["regions"]),
                             (61450, 61447, 28626, 2))
            distances = Counter(abs(a - b) for a, b in zip(indices, indices[1:]))
            self.assertEqual(counts["close_updates"], sum(distances[i] for i in range(9)))
            self.assertEqual(counts["same_updates"], distances[0])

    def test_crossovers_and_all_three_matched_axes(self):
        data = synthetic()
        result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"], result["authority"]),
                         (16, 288, "diagnostic_only"))
        for row, ratios in zip(result["cases"], result["comparisons"], strict=True):
            self.assertEqual(row["case"], ratios["case"])
            self.assertEqual(ratios["over_fixed_first"]["native"], 1 if row["first"] == "fixed" else 2)
            self.assertEqual(ratios["over_longest"]["native"], row["chunk"] / (1 << 20))
            self.assertEqual(ratios["over_pair"]["native"], row["words"] // 2)
        data["rows"][0], data["rows"][1] = data["rows"][1], data["rows"][0]
        with self.assertRaisesRegex(ValueError, "different loop schedule"):
            study.score(data)

    def test_counter_corruption_across_all_repeats(self):
        data = synthetic()
        for arm in ("before", "current"):
            for key, value in (("regions", 1), ("changes", 1), ("addresses", 28625),
                               ("branch_pairs", 61446), ("pressure_x128", 21960951 if arm == "before" else 1)):
                changed = deepcopy(data)
                for row in changed["rows"]:
                    if row["case"] == "phase-2-4096-fixed" and row["variant"] == arm:
                        row["activity"][key] = value
                with self.assertRaisesRegex(ValueError, f"unexpected {arm} vector phase"):
                    study.score(changed)

    def test_identity_keeps_prior_client_and_guest(self):
        meta = study.identity()
        self.assertEqual((meta["before_source"], meta["before"]),
                         (study.transfer.BEFORE_ALIGNMENT, study.transfer.BEFORE_ALIGNMENT_CLIENT))
        for key in ("cases_sha256", "source_sha256", "binary_sha256", "before", "current"):
            data = dict(meta=dict(meta, **{key: "0" * 64}), model="test", kernel="test", cpu=0, rows=[])
            with self.assertRaisesRegex(ValueError, "different loop experiment"):
                study.score(data)
