"""Exercise the interleaved GCC and Clang design without launching a solver."""
from collections import Counter, defaultdict
from itertools import pairwise, permutations
from unittest import TestCase

from . import device_native as study


class CompilerControls(TestCase):
    def test_same_input_adjacent_and_both_builds_first_at_every_position(self):
        specs = study.specifications(panels=study.BUILDS)
        self.assertEqual(specs, study.device.registered(study.device.LONG) +
                         study.device.registered(study.device.CLANG))
        forward, reverse = (study.schedule(specs, cpu, panels=study.BUILDS) for cpu in (0, 2))
        self.assertEqual(reverse, forward[::-1])
        self.assertEqual(len(forward), 16 * 128)
        groups = defaultdict(list)
        for start in range(0, len(forward), 128):
            self.assertCountEqual(forward[start:start + 128], range(128))
            blocks = []
            for i in range(start, start + 128, 16):
                block = forward[i:i + 16]
                key, = {(specs[j]["problem"], specs[j]["level"] // 2) for j in block}
                blocks.append(key)
                for a, b in zip(block[::2], block[1::2], strict=True):
                    self.assertEqual(abs(a - b), 64)
                    self.assertEqual({k for k in specs[a] if specs[a][k] != specs[b][k]},
                                     {"binary_sha256", "native", "ordinary"})
                groups[key].append(block[::2])
            groups["outer"].append(blocks)
        self.assertEqual(len(groups), 9)
        for key, rows in groups.items():
            if key != "outer":
                for position in zip(*rows, strict=True):
                    self.assertEqual(len(set(position)), 16)
                rows = [[j % 64 for j in row] for row in rows]
            for position in zip(*rows, strict=True):
                self.assertCountEqual(position, rows[0] * 2)
            self.assertEqual(Counter(pair for row in rows for pair in pairwise(row)),
                             Counter({pair: 2 for pair in permutations(rows[0], 2)}))

    def test_replay_keeps_timings_separate_and_rejects_swaps(self):
        specs = study.specifications(panels=study.BUILDS)
        order = study.schedule(specs, 2, panels=study.BUILDS)
        meta = study.metadata(2, order, "test host", "kernel", 2, panels=study.BUILDS)
        rows = []
        for pos, idx in enumerate(order):
            row = study.identity(pos, idx, specs[idx], panels=study.BUILDS)
            self.assertEqual(row["round"], pos // 128 + 1)
            elapsed = (idx + 1) * 1000
            rows.append(dict(row, pid=pos + 10, user_ns=elapsed, system_ns=0, cpu_ns=elapsed, wall_ns=elapsed,
                             minor_faults=0, major_faults=0, peak_rss_kib=128))
        data = dict(meta=meta, rows=rows)
        results = study.validate(data, panels=study.BUILDS)
        self.assertEqual([r["spec"] for r in results], specs)
        for idx, r in enumerate(results):
            self.assertEqual(r["references"], [(idx + 1) * 1000] * 16)
        a, b, *rest = rows
        for bad in (dict(data, rows=[b, a, *rest]),
                    dict(data, rows=[dict(a, binary_sha256=b["binary_sha256"]), b, *rest]),
                    dict(data, meta=dict(meta, registration=study.device.LONG.registration)),
                    dict(data, meta=dict(meta, build={}))):
            with self.assertRaises(ValueError):
                study.validate(bad, panels=study.BUILDS)
        with self.assertRaises(ValueError):
            study.validate(data)


class MemoryControls(TestCase):
    def test_balanced_rust_problem_order_and_implementations(self):
        specs = study.specifications(panels=study.MEMORY)
        order = study.schedule(specs, 0, panels=study.MEMORY)
        self.assertEqual(study.schedule(specs, 2, panels=study.MEMORY), order[::-1])
        self.assertEqual(len(order), 16 * 64)
        blocks, positions = [], defaultdict(set)
        for i in range(0, len(order), 64):
            self.assertCountEqual(order[i:i + 64], range(64))
            blocks.append([])
            for pos in range(i, i + 64, 16):
                block = order[pos:pos + 16]
                problem, = {specs[k]["problem"] for k in block}
                blocks[-1].append(problem)
                for j, k in enumerate(block):
                    positions[k].add(j)
        self.assertTrue(all(len(p) == 16 for p in positions.values()))
        for column in zip(*blocks, strict=True):
            self.assertEqual(Counter(column), dict.fromkeys(study.device.MEMORY.problems, 4))
        self.assertEqual(Counter(pair for row in blocks for pair in pairwise(row)),
                         dict.fromkeys(permutations(study.device.MEMORY.problems, 2), 4))


class WindowControls(TestCase):
    def test_each_seed_leads_eight_rounds_and_each_case_uses_each_position(self):
        specs = study.specifications(panels=study.WINDOW)
        order = study.schedule(specs, 0, panels=study.WINDOW)
        self.assertEqual(study.schedule(specs, 2, panels=study.WINDOW), order[::-1])
        self.assertEqual(len(order), 16 * 32)
        starts = Counter()
        positions = defaultdict(set)
        for pos in range(0, len(order), 32):
            self.assertCountEqual(order[pos:pos+32], range(32))
            starts[specs[order[pos]]["seed"]] += 1
            for block in (pos, pos + 16):
                group = order[block:block+16]
                self.assertEqual(len({specs[i]["seed"] for i in group}), 1)
                for j, index in enumerate(group):
                    positions[index].add(j)
        self.assertEqual(starts, dict.fromkeys(study.device.WINDOW.seeds, 8))
        self.assertTrue(all(len(p) == 16 for p in positions.values()))
