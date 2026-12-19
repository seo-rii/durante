"""Check adjacent conditional histories independently of native timing."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import branch_spacing as study
from experiments.locality.test_fixtures import activity_v2


# Four conditional sites are sampled in the visit loop. In the first
# two layouts the old history interleaved two of them in one slot.
# Entries are (old pairs, old changes, changes with separate slots).
COUNTS = {
    "sorted": (14307, 83, 495),
    "alternating": (13428, 271, 970),
    "mixed": (13450, 307, 1023),
}


def synthetic():
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        ns = 1000 * (1 + spec["shift"])
        row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                   cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            pairs, changes, separate = COUNTS[spec["order"]]
            if arm == "current" or spec["shift"] >= 2:
                pairs, changes = 16372, separate
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=16377, addresses=4021, regions=8,
                                   branch_pairs=pairs, changes=changes, pressure_x128=2000000,
                                   **activity_v2(periodic_changes=17))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class BranchSpacing(TestCase):
    def test_three_balanced_orders_and_equal_work_in_all_layouts(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "3d803cd08aa504a0b0bee22eb3eda5fe883070deb0bd36a479fda2c078d97bef")
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 3)
        for order in study.ORDERS:
            data = study.stdin(order)
            self.assertEqual(Counter(data), {1: 16384, 255: 16384})
            changes = sum(a != b for a, b in zip(data, data[1:]))
            if order == "mixed":
                self.assertTrue(15000 < changes < 18000)
            else:
                self.assertEqual(changes, 1 if order == "sorted" else 32767)
            offset = 32768 * sum(range(256))
            sums = [sum(256 * i + offset for i, v in enumerate(data, 1) if v == key) for key in (255, 1)]
            group = [s for s in specs if s["order"] == order]
            self.assertCountEqual([s["shift"] for s in group], range(4))
            for spec in group:
                self.assertEqual((spec["visits"], spec["instructions"]), (8388608, 67110168))
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(data))
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<QQ", *sums)))

    def test_jump_width_and_fall_through_must_match_the_history(self):
        for n in range(4):
            text = bytearray(4096 + 256)
            sign = 4096 + 0x48 + n
            text[sign - 5:sign + 2] = bytes((0x80, 0x3e, 0, 0x74, 0x71 - n, 0x7f, 0x12))
            for arm in (sign + 2, sign + 20):
                text[arm:arm + 3] = bytes.fromhex("49 ff c3")
            text[0x1080:0x1084] = bytes.fromhex("41 ff c8 75")
            study.check_layout(text, n)
            for offset in (-5, -1, 0, 1, 2, 20):
                changed = text.copy()
                changed[sign + offset] ^= 1
                with self.assertRaisesRegex(ValueError, "layout"):
                    study.check_layout(changed, n)

    def test_instruction_boundaries_and_wrap_between_passes(self):
        # Exercise both sides of each block boundary on two passes
        # through one negative and one positive input byte.
        offsets = (-1, 0, 1, 2, 3, 4, 5, 9, 10, 12, 13, 17, 18, 19, 20,
                   21, 23, 25, 26, 33, 34, 39, 40, 41, 42)
        with mock.patch.multiple(study, ROWS=2, ROUNDS=2, PASS=21, stdin=lambda _: b"\xff\x01",
                                 sample_positions=lambda _: [12 + k for k in offsets]):
            common = dict(blocks=25, addresses=4, regions=1)
            self.assertEqual(study.samples.__wrapped__("toy", 0, 4),
                             (dict(common, branch_pairs=10, changes=2), 1))
            self.assertEqual(study.samples.__wrapped__("toy", 0, 2),
                             (dict(common, branch_pairs=13, changes=4), 3))

    def test_history_collision_and_crossover(self):
        data = synthetic()
        arms = defaultdict(list)
        for row in data["rows"]:
            arms[row["case"]].append(row["variant"])
        for schedule in arms.values():
            triples = zip(*[iter(schedule)] * 3, strict=True)
            self.assertCountEqual(triples, permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 12, 216))
        for case in result["cases"]:
            _, old, new = COUNTS[case["order"]]
            self.assertEqual(case["before_sign_changes"], old if case["shift"] < 2 else new)
            self.assertEqual(case["current_sign_changes"], new)
            self.assertEqual(case["current_periodic_changes"], 17)
        for comp in result["comparisons"]:
            self.assertEqual(comp["max_over_min"]["native"], 4)
            self.assertGreater(comp["max_over_min"]["before"], 1)
            self.assertEqual(comp["max_over_min"]["current"], 1)

    def test_reject_wrong_build_order_missing_sample_or_repeated_count_error(self):
        with mock.patch.multiple(study.model, NEW_SOURCE=study.transfer.BEFORE_COMPARISONS,
                                 NEW_CLIENT=study.transfer.BEFORE_COMPARISONS_CLIENT):
            with self.assertRaisesRegex(ValueError, "two distinct clients"):
                study.capture(None, None, {})
        data = synthetic()
        with self.assertRaises(ValueError):
            study.score(dict(data, meta=dict(data["meta"], binary_sha256={})))
        rows = data["rows"]
        for wrong in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=wrong))
        for arm in ("before", "current"):
            for field in ("instructions", "branch_pairs", "changes", "addresses", "regions"):
                modified = deepcopy(data)
                for row in modified["rows"]:
                    if row["case"] == "shift-0-mixed" and row["variant"] == arm:
                        target = row if field in row else row["activity"]
                        target[field] += 1
                with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                    study.score(modified)
        different = deepcopy(data)
        for r in different["rows"]:
            if r["case"] == "shift-1-mixed" and r["variant"] == "current":
                r["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "different work across shifts"):
            study.score(different)
        next(r for r in rows if r["variant"] == "current")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
