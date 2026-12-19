"""Check independent streams without using timings as an oracle."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack, pack_into
from unittest import TestCase, mock

from experiments.locality import disjoint_pair as study
from experiments.locality.test_fixtures import activity_v2


# Region insertions under target-only and greater-motion selection,
# target selections under greater motion, and successive far moves.
EXPECTED = {
    ("near", "sorted"): (260, 770, 1632, 0),
    ("near", "mixed"): (260, 769, 1640, 0),
    ("scan", "sorted"): (2966, 2966, 4159, 3184),
    ("scan", "mixed"): (2905, 2949, 4098, 1854),
    ("random", "sorted"): (2886, 2892, 4147, 4127),
    ("random", "mixed"): (2887, 2889, 4153, 4127),
}
CHANGES = {"sorted": 31, "mixed": 2089}
# The older client sees only the 256 key pages. For the new client
# record regions, target selections, waits and their total pressure.
EXPECTED_LEA = {
    ("near", "sorted"): (770, 3043, 0, 0),
    ("near", "mixed"): (771, 3065, 0, 0),
    ("scan", "sorted"): (3506, 6038, 2717, 3721953),
    ("scan", "mixed"): (3587, 5930, 1604, 2192340),
    ("random", "sorted"): (3471, 6031, 6010, 11458626),
    ("random", "mixed"): (3458, 6025, 5976, 11404152),
}
CHANGES_LEA = {"sorted": 31, "mixed": 2960}


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        dense = spec["form"].endswith("dense")
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (2 if dense else 1) * (3 if spec["profile"] == "random" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            key = spec["profile"], spec["order"]
            current = arm == "current"
            if spec["layout"] == "lea":
                motion, _, _, extra = EXPECTED_LEA[key]
                regions = motion if current else 256
                addresses = 9881 if current else 3843
                blocks, pairs, changes = 19194, 11955, CHANGES_LEA[spec["order"]]
                pressure = 1331250 + (extra if current else 0)
            else:
                target, motion, _, waits = EXPECTED[key]
                regions = motion if current else 767 if dense else target
                addresses = 8016
                blocks, pairs, changes = 17145, 9985, CHANGES[spec["order"]]
                pressure = 1347074 + (1888 * waits if current else 0)
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, branch_pairs=pairs,
                                   addresses=addresses, regions=regions, changes=changes,
                                   pressure_x128=pressure, **activity_v2(periodic_changes=1))
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class DisjointPair(TestCase):
    def test_pairs_share_input_output_and_instruction_count(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "069e1852cd5e952440ebad1519b3d89e0e592ec605b3785b88ab72e69f817dac")
        self.assertEqual({(s["layout"], s["visits"], s["instructions"]) for s in specs},
                         {("plain", 4194304, 70254700), ("lea", 4194304, 78643308)})
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 6)
        pairs = defaultdict(set)
        for spec in specs:
            pairs[spec["input_sha256"], spec["expected_sha256"]].add(spec["form"])
        self.assertEqual(len(pairs), 6)
        self.assertTrue(all(forms == {"target", "dense", "lea-target", "lea-dense"} for forms in pairs.values()))

    def test_checksum_uses_both_words_and_continues_between_passes(self):
        lines = [6, 1, 3, 0, 5, 4, 2, 7]
        data = pack("<8I", *(64 * x for x in lines))
        targets = [0, 17, 2, 19, 4, 21, 6, 23]
        sums = [0, 0]
        for pos, line in enumerate(lines * 3):
            left, right = targets[line], 8 + pos % 8
            sums[left > right] += (pos + 1) * (left + right)
        with mock.patch.multiple(study, ROWS=8, ROUNDS=3), mock.patch.object(study, "stdin", return_value=data):
            self.assertEqual(study.answer.__wrapped__("random", "mixed"), pack("<QQ", *sums))

    def test_only_mov_order_changes(self):
        for layout, target, dense in (("plain", "48 8b 03", "48 8b 17"), ("lea", "49 8b 06", "49 8b 17")):
            a = bytes.fromhex(f"{target} {dense} 48 39 d0 77 0c")
            b = bytes.fromhex(f"{dense} {target} 48 39 d0 77 0c")
            study.check_layout(a, b, layout)
            for left, right in ((a, a), (a * 2, b * 2), (a, b[:-1] + b"\x00"), (a, b.replace(b"\xd0", b"\xc2"))):
                with self.assertRaisesRegex(ValueError, "different disjoint layout"):
                    study.check_layout(left, right, layout)

    def test_page_selection_and_branch_counts(self):
        for (profile, order), (target, motion, choices, waits) in EXPECTED.items():
            counts, regions, selected = study.samples(profile, order)
            self.assertEqual(counts, dict(blocks=17145, branch_pairs=9985, changes=CHANGES[order], addresses=8016))
            self.assertEqual(regions, dict(target=target, dense=767, motion=motion))
            self.assertEqual(selected, dict(pair_samples=4159, motion_targets=choices, waits=waits,
                                            base_pressure_x128=1347074, wait_pressure_x128=1888 * waits))
        for (profile, order), (motion, choices, waits, extra) in EXPECTED_LEA.items():
            counts, regions, selected = study.samples(profile, order, "lea")
            self.assertEqual(counts, dict(blocks=19194, branch_pairs=11955, changes=CHANGES_LEA[order],
                                          addresses=9881))
            self.assertEqual(regions, dict(keys=256, motion=motion))
            self.assertEqual(selected, dict(pair_samples=6038, motion_targets=choices, waits=waits,
                                            base_pressure_x128=1331250, wait_pressure_x128=extra))

    def test_sample_boundaries(self):
        start = 11 + 12 * 262144 + 5
        stop = start + 3 + 16 * 262144
        positions = [0, 11, 22, start - 6]
        for first in (start + 3, stop - 16):
            positions.extend(first + i for i in (0, 2, 3, 6, 7, 10, 11, 15))
        with mock.patch.object(study, "sample_positions", return_value=positions):
            counts, regions, selected = study.samples.__wrapped__("scan", "sorted")
        self.assertEqual(counts, dict(blocks=20, branch_pairs=8, changes=3, addresses=11))
        self.assertEqual(regions, dict(target=4, dense=4, motion=4))
        self.assertEqual(selected, dict(pair_samples=4, motion_targets=4, waits=0,
                                        base_pressure_x128=1506, wait_pressure_x128=0))
        for outside in (10, start - 5, start + 2, stop, 70254700 - 12):
            with mock.patch.object(study, "sample_positions", return_value=[0, outside]):
                with self.assertRaisesRegex(ValueError, "unexpected setup or exit"):
                    study.samples.__wrapped__("scan", "sorted")

    def test_each_stream_compared_to_its_own_previous_value(self):
        # Dense strides are 8192 bytes. Select target on first use and
        # equal motion, dense on a shorter step, then target moving back.
        contents = bytearray(4 * 3073)
        positions = []
        for i, offset in enumerate((0, 8192, 12288, 0)):
            index = 1024 * i
            pack_into("<I", contents, 4 * index, offset)
            positions.append(study.START + 3 + 16 * index + 3)
        with mock.patch.object(study, "stdin", return_value=contents), \
                mock.patch.object(study, "sample_positions", return_value=positions):
            counts, regions, selected = study.samples.__wrapped__("random", "sorted")
        self.assertEqual(counts["addresses"], 4)
        self.assertEqual(regions, dict(target=3, dense=4, motion=3))
        self.assertEqual(selected, dict(pair_samples=4, motion_targets=3, waits=0,
                                        base_pressure_x128=640, wait_pressure_x128=0))

    def test_far_steps_may_alternate_operands(self):
        # First the target advances exactly 32 KiB, then the dense pointer.
        # A short step breaks the pair even when the selected stream changes.
        positions = []
        contents = bytearray(4 * 8200)
        for index, offset in ((0, 0), (1, 32768), (4097, 32768), (4098, 0), (8193, 0), (8194, 32768)):
            pack_into("<I", contents, 4 * index, offset)
            positions.append(study.START + 6 + 16 * index)
        with mock.patch.object(study, "stdin", return_value=contents), \
                mock.patch.object(study, "sample_positions", return_value=positions):
            _, _, selected = study.samples.__wrapped__("random", "sorted")
        self.assertEqual(selected, dict(pair_samples=6, motion_targets=4, waits=2,
                                        base_pressure_x128=960, wait_pressure_x128=3776))

    def test_computed_pair_charges_distance_before_capping(self):
        # Three eligible moves. The 32 KiB move adds 1365. At 512 KiB
        # and 4 MiB the budget has only 2048 - 107 left for each wait.
        data = pack("<5I", 0, 32768, 0, 524288, 524288 + 4194304)
        positions = [study.START + 6 + 18 * i for i in range(5)]
        with mock.patch.object(study, "stdin", return_value=data), \
                mock.patch.object(study, "sample_positions", return_value=positions):
            counts, regions, selected = study.samples.__wrapped__("random", "sorted", "lea")
        self.assertEqual(counts["addresses"], 5)
        self.assertEqual(regions, dict(keys=0, motion=4))
        self.assertEqual(selected, dict(pair_samples=5, motion_targets=5, waits=3,
                                        base_pressure_x128=535, wait_pressure_x128=1365 + 2 * 1941))

    def test_six_orders_and_matching_current_estimates(self):
        data = synthetic()
        arms = defaultdict(list)
        for row in data["rows"]:
            arms[row["case"]].append(row["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 24, 432))
        self.assertEqual((len(result["matched"]), len(result["comparisons"])), (12, 8))
        for item in result["matched"]:
            self.assertEqual(item["dense_over_target"], dict(native=2, before=1, current=1))
        for item in result["comparisons"]:
            order = item["order"]
            if item["form"].startswith("lea-"):
                ratio = (1331250 + EXPECTED_LEA["random", order][3]) / (1331250 + EXPECTED_LEA["scan", order][3])
            else:
                waits = 3184 if order == "sorted" else 1854
                ratio = (1347074 + 1888 * 4127) / (1347074 + 1888 * waits)
            self.assertEqual(item["random_over_scan"], dict(native=3, before=1, current=ratio))

    def test_reject_changed_estimate_across_orders(self):
        data = synthetic()
        for form in ("dense", "lea-dense"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == "current" and row["case"] == f"{form}-random-mixed":
                    row["activity"]["periodic_changes"] += 1
            with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]), \
                    self.assertRaisesRegex(ValueError, "across MOV orders"):
                study.score(changed)

    def test_reject_equal_but_wrong_work(self):
        data = synthetic()
        for arm, key, layout in product(("before", "current"), ("pressure_x128", "load_delay_x4", "excess_x4",
                                                                "addresses"), study.LAYOUTS):
            changed = deepcopy(data)
            names = {f"{form}-random-mixed" for form in study.LAYOUTS[layout]}
            for row in changed["rows"]:
                if row["variant"] == arm and row["case"] in names:
                    row["activity"][key] += 1
            with self.subTest(arm=arm, key=key, layout=layout), self.assertRaisesRegex(ValueError, "unexpected disjoint"):
                study.score(changed)

    def test_reject_stable_but_wrong_counts_or_order(self):
        data = synthetic()
        for arm, key in product(("before", "current"), ("instructions", "blocks", "changes", "addresses", "regions")):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == arm and row["case"] == "dense-random-mixed":
                    target = row if key in row else row["activity"]
                    target[key] += 1
            with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                study.score(changed)
        with self.assertRaisesRegex(ValueError, "different loop experiment"):
            study.score(dict(data, meta=dict(data["meta"], binary_sha256=None)))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][1:]))
