"""Check serial load samples and crossover receipts without a timing gate."""
from array import array
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import chain_forms, chain_width as study
from experiments.locality.test_fixtures import activity_v2


# Instructions, regular samples and sampled reads with a successor.
COUNTS = {3: (32505880, 7941, 6145), 5: (49283098, 12037, 10241),
          8: (74448925, 18169, 16373), 12: (108003361, 26363, 24567)}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, width, bits = spec["case"], spec["width"], spec["bits"]
        repeats[name, arm] += 1
        ns = 100 * width * repeats[name, arm] * (3 if bits == 20 else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            _, blocks, pairs = COUNTS[width]
            regions = 1022 if (width, bits) == (3, 20) else 1 << (bits - 10)
            current = arm == "current"
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(version=1, serial_pairs=pairs, serial_far=pairs, parallel_pairs=0, parallel_far=0)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, branch_pairs=blocks - 3,
                                   addresses=pairs, regions=regions, pressure_x128=500000,
                                   **activity_v2(bounded_hops=pairs // 2 if current else 0,
                                                 load_delay_x4=7654 if current else 4321))
        rows.append(row)
    return dict(meta=study.identity(), cpu=6, model="synthetic", kernel="test", rows=rows)


class ChainWidth(TestCase):
    def test_fixed_allocation_and_number_of_hops(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "b55698c32e0a1e01ac2272d68dd147d3edd17fdff117cdf78bda7b1a7692093b")
        self.assertEqual(len(specs), 36)
        self.assertEqual(len(set(study.BINARIES.values())), 4)
        for bits in (11, 13, 14, 15, 16, 17, 18, 19, 20):
            raw = pack("<I", (1 << bits) - 1)
            group = [s for s in specs if s["bits"] == bits]
            self.assertCountEqual([s["width"] for s in group], [3, 5, 8, 12])
            for s in group:
                self.assertEqual((s["bytes"], s["visits"]), (4 << bits, 8388609))
                self.assertEqual(s["instructions"], 21 + 7 * 1048576 + s["width"] * 8388609)
                self.assertEqual(s["input_sha256"], study.benchmark.sha(raw))
                # Both walks finish one hop beyond an integral number of cycles.
                self.assertEqual(s["expected_sha256"], study.benchmark.sha(chain_forms.expected(bits, "direct")))

    def test_sampled_indices_pages_and_byte_distances_on_the_full_permutation(self):
        # Generate an entire cycle directly to check the producer's affine jumps.
        ring = array("I")
        value = 0
        for _ in range(1048576):
            ring.append(value)
            value = (0x9e3779c1 * value + 0x6a09e621) % 1048576
        self.assertEqual(value, 0)
        for width, (instructions, blocks, pairs) in COUNTS.items():
            start = 12 + 7 * 1048576
            visits = [(pos - start) // width for pos in study.sample_positions(instructions)
                      if start <= pos < instructions - 9]
            self.assertEqual(study.sample_plan(width)[1], tuple(ring[i % len(ring)] for i in visits))
            for bits in study.BITS:
                size = 1 << bits
                pages, far = set(), 0
                for i in visits:
                    a, b = ring[i % len(ring)] % size, ring[(i + 1) % len(ring)] % size
                    pages.add(a // 1024)
                    far += 4 * abs(b - a) > 64
                self.assertEqual(study.samples(width, bits),
                                 dict(blocks=blocks, branch_pairs=blocks - 3, changes=0, serial_pairs=pairs,
                                      serial_far=far, addresses=len(visits), regions=len(pages)))

    def test_last_load_has_no_successor(self):
        start, stop = study.START, COUNTS[5][0] - 9
        positions = [0, 24, start - 3, start - 1, start + 5, stop - 6, stop - 1, stop]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            counts, indices = study.sample_plan.__wrapped__(5)
        self.assertEqual(counts, dict(blocks=8, branch_pairs=3, changes=2, addresses=3, serial_pairs=2, serial_far=2))
        self.assertEqual((len(indices), indices[-1]), (3, 0))

    def test_rotation_and_ratios_at_fixed_width_or_fixed_footprint(self):
        prior = study.transfer
        with mock.patch.multiple(study.model, NEW_CLIENT=prior.BEFORE_INDEXED_CLIENT, NEW_SOURCE=prior.BEFORE_INDEXED):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]), (prior.BEFORE_INDEXED, prior.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 36, 648))
        first = result["cases"][0]
        self.assertEqual(first["native_ns"], 1050)
        self.assertEqual((first["before_bounded_hops"], first["current_bounded_hops"]), (0, 3072))
        self.assertEqual((first["before_load_delay_x4"], first["current_load_delay_x4"]), (4321, 7654))
        self.assertEqual([item["bits"] for item in result["comparisons"]], list(study.BITS))
        for item in result["comparisons"]:
            for width in (5, 8, 12):
                self.assertEqual(item[f"width_{width}_over_3"]["native"], width / 3)
        self.assertEqual([item["largest_over_smallest"]["native"] for item in result["matched"]], [3] * 4)

    def test_reject_wrong_work_schedule_and_hops_in_either_client(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before_source", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for i, field in enumerate(("instructions", "movs_entries", "blocks", "serial_pairs", "serial_far",
                                   "parallel_pairs", "addresses", "regions", "branch_pairs", "indirect")):
            arm = ("before", "current")[i % 2]
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "chain-20-3" and row["variant"] == arm:
                    target = row if field in row else row["locality"] if field in row["locality"] else row["activity"]
                    target[field] += -1 if field == "serial_far" else 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in data["rows"] if r["variant"] == "current")["activity"]["load_delay_x4"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
