"""Check half-open intervals, permutations, nested sample sizes and both native algorithms."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import cargoes
from collect import Invalid


def brute(rows):
    return max(sum(w for start, stop, w in rows if start <= t < stop)
               for t in range(max(stop for _, stop, _ in rows)))


class Cargoes(TestCase):
    def test_arrival_and_departure_at_the_same_time(self):
        self.assertEqual(cargoes.peak([(0, 1, 8), (0, 1, 1), (1, 3, 7), (1, 2, 2)]), 9)
        events = [(s, t, w) for s in range(3) for t in range(s + 1, 4) for w in (1, 5)]
        for rows in product(events, repeat=3):
            self.assertEqual(cargoes.peak(rows), brute(rows), rows)

    def test_generator_and_parameter_bounds(self):
        rows = [(0, 6, 979807), (0, 3, 534834), (0, 2, 849641),
                (0, 8, 611124), (1, 4, 713987), (1, 7, 968326)]
        self.assertEqual(cargoes.bookings(6, 0, 8, 0), rows)
        self.assertEqual(cargoes.bookings(6, 0, 8, 1), [rows[i] for i in (0, 2, 1, 4, 3, 5)])
        for args in ((0, 0, 1, 0), (65537, 0, 1, 0), (1, -1, 8, 0), (1, 2**32, 8, 0),
                     (1, 0, 0, 1), (1, 0, 8193, 1), (1, 0, 8, 2)):
            with self.assertRaises(Invalid):
                cargoes.bookings(*args)
        for args in ((1, "mixed", "long"), (4096, "bad", "long"), (4096, "mixed", "bad")):
            with self.assertRaises(Invalid):
                cargoes.generate(*args)

    def test_same_bookings_in_other_orders(self):
        seed = 0xAC593B20
        sizes = (4096, 16384, 49152)
        spans = {"short": 8, "long": 8192}
        expected = {"short": (19_138_592, 20_183_909, 20_435_018),
                    "long": (3_030_852_968, 9_625_915_987, 12_972_196_455)}
        self.assertEqual(cargoes.SAMPLES, tuple(product(sizes, ("ordered", "mixed"), spans)))
        for overlap, span in spans.items():
            previous = []
            for n, answer in zip(sizes, expected[overlap], strict=True):
                ordered = cargoes.bookings(n, seed, span, 0)
                mixed = cargoes.bookings(n, seed, span, 1)
                self.assertNotEqual(ordered, mixed)
                self.assertCountEqual(ordered, mixed)
                self.assertEqual(ordered[:len(previous)], previous)
                previous = ordered
                for flag, layout in enumerate(("ordered", "mixed")):
                    data, out = cargoes.generate(n, layout, overlap)
                    self.assertEqual(data, f"{n} {seed} {span} {flag}\n".encode("ascii"))
                    self.assertEqual(out, f"{answer}\n".encode("ascii"))

    def test_schedule_and_comparisons(self):
        labels = set(cargoes.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(cargoes.schedule, cargoes.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:384][::-1] + a[384:480][::-1] + a[480:][::-1])

        def collect(_, pairs, *, choices=False):
            pairs = list(pairs)
            self.assertEqual(len(set(pairs)), len(pairs))
            for left, right in pairs:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                x, y = left.split("/"), right.split("/")
                self.assertEqual(sum(a != b for a, b in zip(x, y, strict=True)), 1)
                if choices:
                    self.assertEqual(left.replace("-heap/", "-sweep/"), right)
                else:
                    self.assertEqual(x[0], y[0])
            return set(pairs)

        with patch.object(cargoes.trial, "contrasts", collect):
            groups = cargoes.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(methods=24, layouts=24, overlaps=24, sizes=32))
        self.assertEqual(len(set.union(*groups.values())), 104)
        for name, index, levels in (("layouts", 2, cargoes.LAYOUTS), ("overlaps", 3, cargoes.OVERLAPS),
                                    ("sizes", 1, cargoes.SIZES)):
            self.assertEqual({(a.split("/")[index], b.split("/")[index]) for a, b in groups[name]},
                             set(pairwise(map(str, levels))))

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_native_bookings(self):
        inputs = [cargoes.generate(*args) for args in cargoes.SAMPLES]
        for args in ((1, 0, 1, 1), (6, 0, 8, 0), (8, 0, 1, 1), (73, 12, 13, 1),
                     (4, 2**32 - 1, 8192, 0), (65536, 2**32 - 1, 8192, 1)):
            rows = cargoes.bookings(*args)
            answer = brute(rows) if len(rows) < 100 else cargoes.peak(rows)
            inputs.append((("%d %d %d %d\n" % args).encode("ascii"), f"{answer}\n".encode("ascii")))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cargoes.trial.prepare(root, ("cargoes.cpp", "cargoes.rs"), cargoes.COMMANDS, ())
            for name in cargoes.BUILDS:
                for data, answer in inputs:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, answer, b""), (name, data))
                for data in (b"", b"0 0 1 0", b"65537 0 8 0", b"1 -1 8 0", b"1 4294967296 8 0",
                             b"1 2 0 0", b"1 0 8193 1", b"1 0 1 2", b"1 0 1", b"1 0 1 1 extra"):
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual(p.stdout, b"")
