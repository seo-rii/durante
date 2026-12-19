"""Offline checks of REP work, active ranges and the frozen price replay."""
from collections import Counter
from copy import deepcopy
from statistics import median
from struct import pack, pack_into
import unittest

from experiments.locality import bulk, revision


class Bulk(unittest.TestCase):
    def test_active_prefix_and_untouched_suffix(self):
        cases = list(bulk.cases())
        self.assertEqual(len(cases), 10)
        self.assertEqual({c["bytes_per_array"] for c in cases},
                         {8 << 10, 64 << 10, 1 << 20, 8 << 20, 32 << 20})
        self.assertEqual(len({c["expected_sha256"] for c in cases}), 10)
        for case in cases:
            size = case["bytes_per_array"]
            self.assertEqual(case["input_sha256"], bulk.benchmark.sha(pack("<I", size)))
            output = bytearray(b"\xff" * 32768)
            for page in range(size // 4096):
                marker = page + 1 if case["operation"] == "movs" else 0xa5a5
                pack_into("<HH", output, 4 * page, marker, marker)
            self.assertEqual(case["expected_sha256"], bulk.benchmark.sha(output))


class BulkReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(bulk.ARCHIVE)

    def test_equal_instructions_and_bytes_across_active_ranges(self):
        self.assertEqual(revision.model.fingerprint(self.data),
                         "62ba8cebf1c9ea844b694bdb54b9196ad949ed585f423ae3c3853443eac60a29")
        result = bulk.score(self.data)
        self.assertEqual(result["launches"], 90)
        self.assertEqual(result["instructions"], 655395)
        self.assertEqual(result["bytes_per_rep"], 8192)
        self.assertEqual(result["total_bytes"], 512 << 20)
        self.assertEqual(len(result["cases"]), 10)
        for case in result["cases"]:
            rows = [r for r in self.data["rows"] if r["case"] == case["case"]]
            self.assertEqual(Counter(r["arm"] for r in rows), {"native": 7, "v14": 1, "v15": 1})
            native = [r["cpu_ns"] for r in rows if r["arm"] == "native"]
            self.assertEqual(case["native_ns"], median(native))
            self.assertEqual(case["native_range_ns"], [min(native), max(native)])
            expected = (512 << 20, 0) if case["operation"] == "movs" else (0, 512 << 20)
            for row in rows:
                if row["arm"] != "native":
                    self.assertEqual(row["instructions"], 655395)
                    self.assertEqual((row["movs_bytes"], row["stos_bytes"]), expected)

    def test_timing_does_not_enter_prediction(self):
        data = deepcopy(self.data)
        for i, row in enumerate(data["rows"]):
            row.update(cpu_ns=i + 1, wall_ns=i + 2)
        before = bulk.score(self.data)["cases"]
        after = bulk.score(data)["cases"]
        self.assertEqual([r["predicted_ns"] for r in before], [r["predicted_ns"] for r in after])
        self.assertTrue(all(r["predicted_ns"] > 0 for r in after))

    def test_incomplete_or_reordered_runs(self):
        for change in ("missing", "duplicate", "reordered", "wrong_arm", "missing_activity"):
            data = deepcopy(self.data)
            rows = data["rows"]
            if change == "missing":
                rows.pop()
            elif change == "duplicate":
                rows.append(rows[-1])
            elif change == "reordered":
                rows[0], rows[1] = rows[1], rows[0]
            elif change == "wrong_arm":
                rows[0]["arm"] = "v15"
            else:
                del next(r for r in rows if r["arm"] == "v15")["activity"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                bulk.score(data)

    def test_rep_motion_depends_on_span_with_identical_exact_work(self):
        result = bulk.score(self.data)
        for op in ("movs", "stos"):
            cases = [r for r in result["cases"] if r["operation"] == op]
            self.assertEqual([r["wide_bytes"] for r in cases], [0, 0, 0, 511 << 20, 511 << 20])
            self.assertEqual([r["stream_bytes"] for r in cases], [0, 0, 0, 0, 496 << 20])
            self.assertEqual(len({r["without_motion_ns"] for r in cases}), 1)
            self.assertGreater(cases[-1]["predicted_ns"], cases[0]["predicted_ns"])
            data = deepcopy(self.data)
            row = next(r for r in data["rows"] if r["arm"] == "v15" and r["case"] == cases[-1]["case"])
            row["rep_locality"][op + "_stream_bytes"] -= 1
            with self.assertRaisesRegex(ValueError, "REP span"):
                bulk.score(data)

    def test_wrong_settings_and_totals(self):
        for arm, key, value in (
            ("meta", "clock", 0), ("meta", "model_sha256", "0" * 64),
            ("meta", "source_commit", "0" * 40), ("meta", "bytes_per_rep", 4096),
            ("native", "cpu_ns", True), ("native", "wall_ns", -1), ("native", "turn", False),
            ("v14", "instructions", 655394), ("v15", "instructions", 655395.0),
        ):
            data = deepcopy(self.data)
            part = data["meta"] if arm == "meta" else next(r for r in data["rows"] if r["arm"] == arm)
            part[key] = value
            with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                bulk.score(data)
        # A preserved grand total cannot compensate for a swapped operation.
        for arm in ("v14", "v15"):
            data = deepcopy(self.data)
            row = next(r for r in data["rows"] if r["arm"] == arm)
            row["movs_bytes"], row["stos_bytes"] = row["stos_bytes"], row["movs_bytes"]
            with self.subTest(arm=arm), self.assertRaisesRegex(ValueError, "wrong REP work"):
                bulk.score(data)
