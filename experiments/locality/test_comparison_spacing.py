"""Check the guest, both histories, the schedule and sampled counter receipts."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations
from struct import iter_unpack, pack
from unittest import TestCase

from experiments.locality import comparison_spacing as study, revision
from experiments.locality.loop_controls import ComparisonPages


class ComparisonSpacing(TestCase):
    def test_recency_and_overwrite_on_double_collision(self):
        # A primary hit refreshes recency. The fifth page replaces
        # page one in the main set and overwrites the alternate slot.
        for start in (0, 1, 63, 67, 2 ** 51):
            pages = ComparisonPages()
            visits = (0, 1, 2, 3, 0, 4, 1, 5, 0, 2)
            misses = [pages.insert(start + 64 * 67 * i) for i in visits]
            self.assertEqual(misses, [True] * 4 + [False, True, True, True, False, True])

    def test_primary_hit_does_not_displace_and_alternate_hit_promotes(self):
        history = ComparisonPages()
        pages = [0, 67, 0, 64, 128, 192, 256, 0, 64, 64 + 67, 64]
        self.assertEqual([history.insert(p) for p in pages],
                         [True, True, False, True, True, True, True, True, False, True, False])

    def test_dense_and_conflicting_runs(self):
        for step, count in ((1, 256), (64, 64), (65, 64), (67, 64)):
            for previous in (False, True):
                pages = ComparisonPages(previous=previous)
                misses = sum(pages.insert(step * i) for _ in range(3) for i in range(count))
                self.assertEqual(misses, 3 * count if previous and step == 64 else count)

    def test_keys_branch_order_and_checksums(self):
        cases = list(study.cases())
        self.assertEqual(study.model.fingerprint(cases),
                         "f8241fd719fa0df8c409cf9decb4ae5a549b20f5a5c9a13de117193b8f814d3f")
        self.assertEqual(len({s["input_sha256"] for s in cases}), 42)
        self.assertEqual({s["instructions"] for s in cases}, {58730778})
        outcomes = {}
        for case in cases:
            pages, step, order = case["pages"], case["step"], case["order"]
            data = study.stdin(pages, step, order)
            self.assertEqual(study.benchmark.sha(data), case["input_sha256"])
            self.assertEqual(len(data), 65536 * 8)
            cycle = [4096 * step * i for i in range(pages)]
            offsets, keys = zip(*iter_unpack("<II", data))
            self.assertLess(max(offsets), 4096 * 2048)
            self.assertEqual(offsets, tuple((cycle * (1 + 65536 // pages))[:65536]))
            bits = bytes((x >> 12) ^ y for x, y in zip(offsets, keys, strict=True))
            self.assertEqual(set(bits), {0} if order == "fixed" else {0, 1})
            self.assertEqual(sum(bits), 0 if order == "fixed" else 32768)
            self.assertEqual(outcomes.setdefault(order, bits), bits)
            shift = 65536 * sum(range(64))
            sums = [sum(64 * i + shift for i, b in enumerate(bits, 1) if b == bit)
                    for bit in (0, 1)]
            self.assertEqual(study.benchmark.sha(pack("<QQ", *sums)), case["expected_sha256"])
        for args in ((2, 2048, "fixed"), (7, 0, "fixed"), (0, -1, "fixed"), (7, 65, "unknown")):
            with self.assertRaises(ValueError):
                study.stdin(*args)

    def test_exact_samples_for_constant_and_changing_outcomes(self):
        counts, base, probes = study.samples()
        self.assertEqual(counts, dict(blocks=14340, addresses=5238, regions=128, branch_pairs=7039))
        self.assertEqual((base, len(probes)), (1057106, 3069))
        specs = {s["case"]: s for s in study.cases()}
        for case, old, new in (
            ("7x64/fixed", (3265106, 129371), (1076306, 426)),
            ("7x65/fixed", (1076306, 426), (1076306, 426)),
            ("7x64/shuffle", (6068306, 183611), (6068306, 54666)),
            ("32x64/shuffle", (6715730, 879719), (6715730, 79030)),
            ("16x128/fixed", (5263826, 744642), (1089746, 3497)),
            ("64x32/shuffle", (6817490, 870889), (6817490, 86837)),
        ):
            for previous, (pressure, delay) in ((True, old), (False, new)):
                self.assertEqual(study.expected(specs[case], previous=previous),
                                 dict(counts, changes=1535 if case.endswith("shuffle") else 0,
                                      pressure_x128=pressure, load_delay_x4=delay))

    def test_archived_crossovers_and_ratios(self):
        data = revision.read(study.ARCHIVE)
        schedule = defaultdict(list)
        for row in data["rows"]:
            schedule[row["case"]].append(row["variant"])
        for order in schedule.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 42, 756))
        self.assertEqual(len(result["ratios"]), 12)
        rows = {(r["pages"], r["step"], r["order"]): r for r in result["cases"]}
        for group in result["ratios"]:
            for arm in ("native", "before", "current"):
                values = [rows[group["pages"], step, group["order"]][arm + "_ns"] for step in group["steps"]]
                self.assertEqual(group[arm], max(values) / min(values))
        worst = result["worst_ratios"]
        self.assertGreater(worst["before"], 9)
        self.assertLess(worst["current"], 1.01)

    def test_reject_wrong_identity_order_or_repeatable_counter_error(self):
        data = revision.read(study.ARCHIVE)
        with self.assertRaisesRegex(ValueError, "different loop experiment"):
            study.score(dict(data, meta=dict(data["meta"], before=data["meta"]["current"])))
        rows = data["rows"]
        for wrong in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=wrong))
        for arm in ("before", "current"):
            for key in ("changes", "pressure_x128", "load_delay_x4", "branch_pairs"):
                altered = deepcopy(data)
                for row in altered["rows"]:
                    if row["variant"] == arm and row["case"] == "7x64/shuffle":
                        row["activity"][key] += 1
                with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                    study.score(altered)
