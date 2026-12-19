"""Replay the frozen stride crossover, including its negative controls."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations
import unittest

from experiments.locality import stream, revision


class Stream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(stream.ARCHIVE)
        cls.result = stream.score(cls.data)

    def test_pending_writes_are_counted_once_only_if_evicted_unread(self):
        writes = [0, 1024, 2048, 3072, 1024]
        # A second write moves 1024 to the MRU end. Reading the oldest
        # page keeps it in the set. The next miss evicts 2048.
        self.assertEqual(stream.region_counts(writes, [0, 4096, 1024]),
                         dict(addresses=3, regions=3, write_evictions=1))
        # Evict one written-and-read page, with no charge for a write.
        self.assertEqual(stream.region_counts([0], [0, 0, 1024, 2048, 3072, 4096, 0]),
                         dict(addresses=7, regions=6, write_evictions=0))

    def test_all_orders_and_exact_work(self):
        self.assertEqual(revision.model.fingerprint(self.data),
                         "d1f3f44f90f04a1fd358b3d49da743a4d69ff8bbd42236927f91e2b859a1fa85")
        self.assertEqual(self.result["launches"], 864)
        self.assertEqual(self.result["instructions"], 134217754)
        history = defaultdict(list)
        before = defaultdict(set)
        for row in self.data["rows"]:
            history[row["case"]].append(row["variant"])
            if row["variant"] == "before":
                before[row["case"].split("-")[0]].add(revision.model.fingerprint(revision.model.features(row)))
        self.assertEqual(len(history), 48)
        for name, labels in history.items():
            triples = list(zip(*[iter(labels)] * 3, strict=True))
            self.assertCountEqual(triples, permutations(("native", "before", "current")), name)
        # One binary and one counter vector per operation, even when
        # footprint and stride change by orders of magnitude.
        self.assertEqual({k: len(v) for k, v in before.items()}, {"load": 1, "store": 1})

    def test_only_dense_steps_participate_in_page_turnover(self):
        # Initialization evicts pending writes even for the sparse arms.
        self.assertEqual(stream.stream_regions("store", 1 << 15, 9),
                         dict(addresses=0, regions=0, write_evictions=3849))
        # The same 36-byte step fits the read threshold, except at wrap.
        self.assertEqual(stream.stream_regions("load", 1 << 15, 9),
                         dict(addresses=24564, regions=32, write_evictions=3881))
        self.assertEqual(stream.stream_regions("store", stream.WORDS, 1),
                         dict(addresses=0, regions=0, write_evictions=20233))
        # Mutate every repetition alike. Schedule and repeatability
        # checks alone cannot reject this wrong page count.
        data = deepcopy(self.data)
        for row in data["rows"]:
            if row["variant"] == "current" and row["case"] == "store-32768-9":
                row["activity"]["write_evictions"] += 1
        with self.assertRaisesRegex(ValueError, "stream page counts"):
            stream.score(data)

    def test_stride_and_footprint_are_separate(self):
        for op in ("load", "store"):
            rows = {(r["bytes"], r["step_bytes"]): r for r in self.result["cases"] if r["operation"] == op}
            self.assertEqual(len(rows), 24)
            small = rows[16 << 10, 4092]
            contiguous = rows[32 << 20, 4]
            large = rows[32 << 20, 4092]
            for (size, step), row in rows.items():
                self.assertEqual(row["before_ns"], small["before_ns"])
                if size == 16 << 10 or step == 4:
                    self.assertEqual(row["pressure_x128"], small["pressure_x128"])
            # The region signal may distinguish a large contiguous
            # footprint from a small strided one at equal pressure.
            self.assertGreater(large["pressure_x128"], 2 * contiguous["pressure_x128"])
            self.assertGreater(large["native_ns"], 2 * contiguous["native_ns"])
            self.assertGreater(large["current_ns"], contiguous["current_ns"])

    def test_consistent_but_impossible_changes_rejected(self):
        for key in ("excess_x4", "divides"):
            data = deepcopy(self.data)
            first = next(r["case"] for r in data["rows"] if r["variant"] == "current")
            for row in data["rows"]:
                if row["variant"] == "current" and row["case"] == first:
                    row["activity"][key] += 1
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "change|operation"):
                stream.score(data)

    def test_corrupt_capture_rejected(self):
        for target, field, value in (("meta", "clock", 0), ("meta", "before", "0" * 64),
                                     ("native", "cpu_ns", True), ("current", "instructions", 123),
                                     ("before", "movs_bytes", 1), ("current", "case", "unknown"),
                                     ("before", "arm", "native"), ("current", "arm", "v14")):
            data = deepcopy(self.data)
            part = data["meta"] if target == "meta" else next(r for r in data["rows"] if r["variant"] == target)
            part[field] = value
            with self.subTest(target=target, field=field), self.assertRaises(ValueError):
                stream.score(data)

    def test_missing_and_nonrepeatable_runs_rejected(self):
        with self.assertRaises(ValueError):
            stream.score(dict(self.data, rows=self.data["rows"][:-1]))
        data = deepcopy(self.data)
        row = next(r for r in data["rows"] if r["variant"] == "current")
        row["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable"):
            stream.score(data)
