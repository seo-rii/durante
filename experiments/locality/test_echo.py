"""Independent convolution, FFT length boundaries and comparison contracts."""
from collections import Counter
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, echo
from collect import Invalid


def naive(a, b):
    out = [0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i + j] += x * y
    return out


def checksum(values):
    result = 14695981039346656037
    for value in values:
        result ^= value % (2**64)
        result = (result * 1099511628211) % (2**64)
    return f"{result}\n".encode()


class Echo(TestCase):
    def test_coefficients(self):
        series = [xs for n in (1, 2, 3) for xs in product((-31, 0, 31), repeat=n)]
        for a, b in product(series, repeat=2):
            self.assertEqual(echo.coefficients(a, b), naive(a, b))
        self.assertEqual(echo.answer([1, -2, 3], [4, 5]), checksum([4, -3, 2, 15]))
        for sign in (-1, 1):
            n, m = 65536, 608
            actual = echo.coefficients([31] * n, [sign * 31] * m)
            self.assertEqual(actual, [sign * 961 * min(i + 1, m, n + m - 1 - i) for i in range(n + m - 1)])

    def test_small_generator(self):
        small = tuple(product((16, 32), (4, 8), echo.LAYOUTS))
        with patch.object(echo, "SAMPLES", small), patch.object(echo, "LENGTHS", (4, 8)):
            for size, m, layout in small:
                data, expected = echo.generate(size, m, layout)
                header, line, taps = data.splitlines()
                a, b = list(map(int, line.split())), list(map(int, taps.split()))
                self.assertEqual(header, f"{len(a)} {m}".encode())
                self.assertEqual((len(a), len(b)), (size - 7 + (layout == "after"), m))
                self.assertEqual(expected, checksum(naive(a, b)))

    def test_design(self):
        self.assertEqual(echo.SAMPLES, tuple(product((16384, 32768, 65536), (128, 608), ("before", "after"))))
        self.assertEqual(echo.STUDY.clients, dict(base=echo.trial.CONTROL, plus=echo.trial.BALANCED))
        for args in [(1024, 128, "after"), (32768, 16, "before"), (65536, 608, "unknown")]:
            with self.assertRaises(Invalid):
                echo.generate(*args)

    def test_registration(self):
        plan = echo.STUDY.plan()
        self.assertEqual(plan["seed"], echo.SEED)
        self.assertEqual(len(plan["samples"]), 12)
        signal, taps = [], []
        for size, m, layout in echo.SAMPLES:
            data, expected = echo.generate(size, m, layout)
            self.assertLessEqual(len(data), 2 << 20)
            head, a, b, end = data.decode("ascii").split("\n")
            n = size - 607 + (layout == "after")
            self.assertEqual((head, end), (f"{n} {m}", ""))
            a, b = list(map(int, a.split())), list(map(int, b.split()))
            self.assertEqual((len(a), len(b)), (n, m))
            self.assertTrue(all(-31 <= x <= 31 for x in a + b))
            self.assertLessEqual(n * m, 40_000_000)
            # Only the long filter crosses a padding boundary after the extra sample.
            padded = 1 << (n + m - 2).bit_length()
            self.assertEqual(padded, size * (2 if m == 608 and layout == "after" else 1))
            common = min(len(signal), n)
            self.assertEqual(signal[:common], a[:common])
            self.assertEqual(taps[:m], b[:len(taps)])
            signal, taps = max(signal, a, key=len), max(taps, b, key=len)
            key = f"{size}/{m}/{layout}"
            self.assertEqual(plan["samples"][key],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=len(data)))

    def test_schedule(self):
        labels = set(echo.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): count for label in labels
                    for arm, count in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(echo.schedule, echo.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        native, mid = 8 * len(labels), 10 * len(labels)
        self.assertEqual(b, a[:native][::-1] + a[native:mid][::-1] + a[mid:][::-1])

    def test_comparisons(self):
        labels = set(echo.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, m, s = a.split("/")
                y, k, t, v = b.split("/")
                if choices:
                    self.assertEqual((n, m, s), (k, t, v))
                    self.assertEqual((x.endswith("-direct"), x.replace("-direct", "-fft")), (True, y))
                else:
                    self.assertEqual(x, y)
                    self.assertEqual(sum((n != k, m != t, s != v)), 1)
                    if n != k:
                        self.assertEqual(2 * int(n), int(k))
                    elif m != t:
                        self.assertEqual((m, t), ("128", "608"))
                    else:
                        self.assertEqual((s, v), ("before", "after"))
            return set(rows)

        with patch.object(echo.trial, "contrasts", collect):
            groups = echo.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        counts = dict(methods=24, layouts=24, lengths=24, sizes=32)
        self.assertEqual({k: len(v) for k, v in groups.items()}, counts)
        self.assertEqual(len(set.union(*groups.values())), sum(counts.values()))
