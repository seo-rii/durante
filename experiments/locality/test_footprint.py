"""Check the matched-work cycle experiment independently of native speed."""
from collections import Counter, defaultdict
import gzip
import json
import struct
import unittest

from experiments.locality import footprint as f


class Footprint(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(gzip.decompress((f.HERE / "footprint.json.gz").read_bytes()))

    def test_setup_and_coverage(self):
        self.assertEqual(f.INSTRUCTIONS, 65_011_739)
        self.assertEqual(len(self.data["rows"]), 216)
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["arm"])
        self.assertEqual(len(orders), 12)
        for sequence in orders.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), f.ORDERS)
        for bits in f.WIDTHS:
            for lanes in f.LANES:
                # All cycles up to 8 MiB complete a whole number of turns.
                if bits <= 20:
                    self.assertEqual(struct.unpack("<4I", f.expected(bits, lanes)), (0, 1, 2, 3))
        self.assertEqual(struct.unpack("<4I", f.expected(23, 1)), (1 << 22, 1, 2, 3))

    def test_cycle_counts(self):
        outcomes = f.score(self.data)
        for lanes in f.LANES:
            sizes = outcomes[str(lanes)]["active_bytes"]
            self.assertEqual(list(map(int, sizes)), [1 << 15, 1 << 20, 1 << 23, 1 << 26])
            self.assertFalse(outcomes[str(lanes)]["identical"])
            regions = [r["regions"] for r in sizes.values()]
            self.assertEqual(regions[0], 8)
            self.assertTrue(all(a < b for a, b in zip(regions, regions[1:])))
            for row in sizes.values():
                self.assertEqual(row["addresses"], 1530)
                # Four reads split evenly over the lanes. One per lane
                # uses a register from the preceding block.
                self.assertEqual(row["indirect"], (4 - lanes) * 1530)
                self.assertEqual(row["excess_x4"], (4 * 5 * (4 // lanes) - 6) * 1530)
        observations = [r for r in self.data["rows"] if r["arm"] == "v15"]
        self.assertEqual(Counter(r["locality"]["serial_far"] for r in observations), {1530: 24, 0: 48})

    def test_pressure_uses_block_length_and_the_longest_chain(self):
        # Entry ends at the first syscall. The seven-instruction fill
        # loop only stores. Every six-instruction walk reads four times,
        # with a recurrence of five cycles per dependent hop.
        for row in self.data["rows"]:
            if row["arm"] != "v15":
                continue
            lanes = int(row["case"].split("-")[-1])
            a = row["activity"]
            walks = a["addresses"]
            fills = a["blocks"] - 1 - walks
            self.assertEqual((fills, walks), (14326, 1530))
            excess = 4 * 5 * (4 // lanes) - 6
            per_walk = (128 * (1 + 2 * 4 + excess) + 3) // 6
            expected = (128 + 2) // 5 + fills * ((128 + 3) // 7) + walks * per_walk
            self.assertEqual(a["pressure_x128"], expected)

    def test_previously_equal_counters_on_identical_binaries(self):
        from experiments.locality import default_model

        earlier = json.loads(gzip.decompress((f.HERE / "footprint-before.json.gz").read_bytes()))
        self.assertTrue(all(v["identical"] for v in f.score(earlier).values()))
        before, after = earlier["meta"], self.data["meta"]
        self.assertNotEqual(before["identity"]["client"], after["identity"]["client"])
        identity = before["identity"] | {"client": after["identity"]["client"]}
        self.assertEqual(before | {"identity": identity}, after)
        for a, b in zip(earlier["rows"], self.data["rows"], strict=True):
            if a["arm"] == "v15":
                self.assertEqual(a["locality"], b["locality"])
                self.assertEqual(a["activity"]["addresses"], 0)
                self.assertEqual(a["activity"]["blocks"], b["activity"]["blocks"])
        model = default_model.read_model()
        with self.assertRaisesRegex(ValueError, "incompatible footprint client"):
            f.score(earlier, model)
        self.assertTrue(all("estimated_reference_ms" in r for group in f.score(self.data, model).values()
                            for r in group["active_bytes"].values()))

    def test_discard_modified_work_and_missing_pairs(self):
        row = next(r for r in self.data["rows"] if r["arm"] == "v15")
        row["instructions"] += 1
        with self.assertRaisesRegex(ValueError, "different work"):
            f.score(self.data)
        row["instructions"] -= 1
        self.data["rows"].pop()
        with self.assertRaises(ValueError):
            f.score(self.data)


if __name__ == "__main__":
    unittest.main()
