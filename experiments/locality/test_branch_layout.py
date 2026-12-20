"""Check both tree layouts against an independent enumeration of all terminal prefixes."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import branch_layout as tree
from collect import Invalid


def terminals(depth):
    """Assign each complete key to a leaf prefix, visiting children in logical ID order."""
    result = {}

    def fill(node, prefix, remaining):
        if not remaining or (remaining == 1 and not node % 3):
            for suffix in range(1 << remaining):
                result[(prefix << remaining) | suffix] = node, depth - remaining
        else:
            first = int(node % 5 in (2, 4))
            fill(node * 2, prefix * 2 + first, remaining - 1)
            fill(node * 2 + 1, prefix * 2 + 1 - first, remaining - 1)

    fill(1, 0, depth)
    return result


def expected(depth, count, bits, seed):
    table = terminals(depth)
    result = length = 0
    for i in range(1, count + 1):
        for shift in (13, -17, 5):
            seed ^= seed << shift if shift > 0 else seed >> -shift
            seed %= 2**32
        leaf, steps = table[seed & ((1 << bits) - 1)]
        result += i * leaf
        length += steps
    return result, length


INVALID = ((1, 1, 1, 1), (20, 1, 1, 1), (2, 0, 1, 1), (2, 131073, 1, 1),
           (2, 1, -1, 1), (2, 1, 3, 1), (2, 1, 2, 0), (2, 1, 2, 2**32))


class BranchLayout(TestCase):
    def test_logical_paths_and_early_exits(self):
        for depth in range(2, 9):
            self.assertEqual(len(terminals(depth)), 1 << depth)
            for bits, seed in product(range(depth + 1), (1, 73, 2**32 - 1)):
                args = depth, 45, bits, seed
                self.assertEqual(tree.classify(*args), expected(*args), args)
        for args in (*INVALID, (True, 1, 1, 1), (2, 1.0, 1, 1), (2, 1, False, 1)):
            with self.assertRaises(Invalid):
                tree.classify(*args)
        for case in ((8.0, "local"), (14, "random"), (10, "global")):
            with self.assertRaises(Invalid):
                tree.generate(*case)

    def test_fixed_queries_cover_both_leaf_depths(self):
        self.assertEqual(len(set(tree.labels())), 24)
        results = [(2547704364082, 1007716), (2738661724129, 1004533),
                   (148675700978962, 1794148), (176138418159308, 1791386),
                   (4666738756839848, 2445560), (5623007459001945, 2446602)]
        for (d, order), (total, steps) in zip(tree.SAMPLES, results, strict=True):
            data, answer = tree.generate(d, order)
            self.assertEqual(data, f"{d} 131072 {6 if order == 'local' else d} 1806444317\n".encode())
            self.assertEqual(answer, f"{total} {steps}\n".encode())
            self.assertLess((d - 1) * tree.COUNT, steps)
            self.assertLess(steps, d * tree.COUNT)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_independent_solvers_and_rejected_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = tree.prepare(root)
            self.assertEqual(plan["samples"], tree.STUDY.plan()["samples"])
            self.assertEqual(set(cases), set(tree.labels()))
            valid = [tree.generate(*sample) for sample in tree.SAMPLES]
            for args in ((2, 1, 0, 1), (5, 140, 1, 7), (7, 1024, 7, 2**32 - 1)):
                valid.append((b"%d %d %d %d\n" % args, b"%d %d\n" % expected(*args)))
            invalid = [b"%d %d %d %d\n" % args for args in INVALID]
            invalid.extend((b"", b"4 2 1", b"4 +2 1 1", b"4 2 1 1a", b"4 2 1 1 1"))
            for name in tree.COMMANDS:
                for raw, answer in valid:
                    p = subprocess.run([root / name], input=raw, capture_output=True, check=True, timeout=10)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (name, raw))
                for raw in invalid:
                    p = subprocess.run([root / name], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, raw))
                    self.assertEqual((p.stdout, p.stderr), (b"", b""), (name, raw))
