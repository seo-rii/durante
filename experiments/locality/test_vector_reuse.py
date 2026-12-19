"""Check consecutive MOVD runs and replay all crossovers without executing a client."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import pairwise, permutations
from pathlib import Path
from struct import unpack, unpack_from
import tempfile
from unittest import TestCase, mock

from experiments.locality import revision, vector_reuse as study
from experiments.locality.test_fixtures import activity_v2


CLOSE = (4221, 321, 2, 0, 22384, 42729, 48407, 48957, 49086, 49150, 49182)
SAME = (159, 16, 0, 0, 0, 0, 0, 0, 1161, 18696, 32894)
NEAR = (1, 0, 0, 0, 141, 465, 526, 529, 521, 325, 174)
STATIONARY = (0, 0, 348, 2787, 14182, 26205, 37581, 43443, 46045, 47500, 48875)
CHANGING = (49199, 49165, 48765, 46312, 34724, 22476, 11100, 5238, 2645, 1386, 163)


def synthetic():
    native = study.model.native
    rows, trial = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, shift, reads = spec["case"], spec["shift"], spec["extra_reads"]
        trial[name, arm] += 1
        ns = 1000 * spec["depth"] * spec["repeats"] * (1 + reads) + 2 * trial[name, arm] - 7
        row = dict(case=name, arm="native" if arm == "native" else "v15", variant=arm, cpu_ns=ns, wall_ns=ns + 10)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            pressure = 26 + 16331 * 32 + 49214 * (75 if reads else 32)
            if arm == "before":
                pressure += 299 * CLOSE[shift]
            else:
                pressure += NEAR[shift] * (299 if spec["depth"] == 1 else 384)
                fixed = (405 if reads else 448) if spec["depth"] == 1 else (491 if reads else 533)
                pressure += STATIONARY[shift] * fixed
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=65546, branch_pairs=65543,
                                   addresses=49214, regions=1, pressure_x128=pressure, **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class VectorReuse(TestCase):
    def test_full_passes_and_equal_outputs(self):
        raw, result = study.fixture()
        seeds = unpack_from("<512I", raw)
        self.assertEqual(unpack_from("<4I", raw, 2056), (0, 3, 5, 11))
        self.assertEqual(unpack_from("<I60xI", raw, 2112), (31, 57))
        self.assertEqual(unpack("<514I", result), tuple(x + 32768 * 19 for x in seeds) + (31 << 24, 57 << 24))
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "430fffaedc8f865b8174da457002aefca3046fdbd33b7621b1739c8c083eab4a")
        self.assertEqual(Counter(s["shift"] for s in specs), dict.fromkeys(range(11), 4))
        for shift in range(11):
            repeats = 2 ** shift
            # Enumerate a whole countdown period, including the split zero run.
            indices = [i // repeats % 512 for i in range(512 * repeats, 0, -1)]
            self.assertEqual(Counter(indices), dict.fromkeys(range(512), repeats))
            passes = (1 << 24) // len(indices)
            same = passes * sum(a == b for a, b in pairwise(indices))
            same += (passes - 1) * (indices[0] == indices[-1])
            for spec in (s for s in specs if s["shift"] == shift):
                self.assertEqual((spec["passes"], spec["repeats"], spec["same_word_pairs"]), (passes, repeats, same))
                self.assertEqual((spec["visits"], spec["instructions"]), (1 << 24, 268435487))
                self.assertEqual(spec["loads"], 6 + (1 << 24) * (1 + spec["extra_reads"]))
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(raw))
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(result))

    def test_block_boundaries_and_countdown_before_decrement(self):
        targets = (0, 20, 23, 24, 35 + 16, 20 + 2 * 16, 24 + 17 * 16, 35 + 34 * 16, 24 + 546 * 16)
        samples = list(zip(targets, range(len(targets))))
        with mock.patch.object(study.vector_update, "sample_targets", return_value=samples):
            counts = study.geometry.__wrapped__(0)
        # Offsets 0, 2044, 1980, 1912, 1912. Exactly 64 bytes qualifies.
        self.assertEqual(counts, dict(blocks=9, branch_pairs=6, addresses=5, regions=1,
                                      close_updates=2, same_updates=1, same_run_updates=0,
                                      warmup_near=1, stationary_updates=1, paired_updates=0, changing_updates=0))
        for pos in (19, study.END - 1, study.END):
            with mock.patch.object(study.vector_update, "sample_targets", return_value=[(0, 0), (pos, 1)]):
                with self.assertRaises(ValueError):
                    study.geometry.__wrapped__(0)

    def test_same_address_across_full_passes_or_within_one_run(self):
        for shift in range(11):
            self.assertEqual(study.geometry(shift), dict(blocks=65546, branch_pairs=65543, addresses=49214, regions=1,
                             close_updates=CLOSE[shift], same_updates=SAME[shift],
                             same_run_updates=SAME[shift] if shift >= 8 else 0, warmup_near=NEAR[shift],
                             stationary_updates=STATIONARY[shift], paired_updates=0, changing_updates=CHANGING[shift]))


class Crossover(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_frozen_build_and_six_orders(self):
        meta = self.data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]),
                         (study.transfer.BEFORE_INDEXED, study.transfer.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["current_source"], meta["current"]), (study.model.NEW_SOURCE, study.model.NEW_CLIENT))
        self.assertEqual(meta["binaries_sha256"], "cd642146d25cf19a3cdba254e71275c2d44f518cdf6524b6d79ccd96bc8df645")
        self.assertEqual((meta["clock"], meta["client_options"], meta["aslr_disabled"]), (False, ["-rep_bytes"], True))
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("native", "before", "current")))

    def test_offline_replay_matched_ratios_and_strict_orders(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / study.ARCHIVE.name
            revision.write(path, self.data)
            result = study.score(revision.read(path))
        self.assertEqual(result, study.score(self.data))
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 44, 792))
        order = result["ordering"]
        self.assertEqual(order["depth"]["before"], dict(ties=22, correct=0))
        self.assertEqual(order["depth"]["current"], dict(ties=2, correct=20))
        self.assertEqual(order["adjacent_repeats"]["before"], dict(ties=0, correct=28))
        self.assertEqual(order["adjacent_repeats"]["current"], dict(ties=0, correct=36))
        for row, item in zip(result["cases"], result["comparisons"], strict=True):
            self.assertEqual(item["case"], row["case"])
            self.assertEqual(row["sampled_loads"], 49214 * (1 + row["extra_reads"]))
            depth = item["over_one_add"]
            self.assertEqual((depth["native"], depth["before"]), (row["depth"], 1))
            self.assertEqual(depth["current"] > 1, row["depth"] == 3 and row["shift"] != 1)
            self.assertEqual(item["over_zero_reads"]["native"], 1 + row["extra_reads"])
            self.assertEqual(item["over_sweep"]["native"], row["repeats"])
            self.assertEqual("over_previous" in item, row["shift"] > 0)
            if row["shift"]:
                self.assertEqual(item["over_previous"]["native"], 2)
        changed = deepcopy(self.data)
        # Touch the minimum of the three-add case without moving either median.
        next(r for r in changed["rows"] if r["variant"] == "native" and r["cpu_ns"] == 1005)["cpu_ns"] = 2995
        ordering = study.score(changed)["ordering"]
        self.assertEqual((ordering["depth"]["stable"], ordering["adjacent_repeats"]["stable"]), (21, 39))

    def test_reject_different_identity_schedule_or_work(self):
        for key in ("before_source", "current", "binaries_sha256", "source_sha256", "cases_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        rows = self.data["rows"]
        for bad in (rows[:-1], [rows[1], rows[0], *rows[2:]], [dict(rows[0], cpu_ns=True), *rows[1:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=bad))
        for key in ("instructions", "movs_entries", "blocks", "branch_pairs", "addresses", "pressure_x128"):
            for arm in ("before", "current"):
                changed = deepcopy(self.data)
                for row in changed["rows"]:
                    if row["variant"] == arm and row["case"] == "depth-3-reads-2-shift-10":
                        target = row if key in row else row["activity"]
                        target[key] += 1
                with self.subTest(key=key, arm=arm), self.assertRaises(ValueError):
                    study.score(changed)
        changed = deepcopy(self.data)
        next(r for r in changed["rows"] if r["variant"] == "current")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(changed)
