"""Cross-check the skyline generator, both algorithms and their matched comparisons."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, skyline
from collect import Invalid


def brute(heights):
    return max((j - i) * min(heights[i:j])
               for i in range(len(heights)) for j in range(i + 1, len(heights) + 1))


class Skyline(TestCase):
    def test_oracle_on_every_short_histogram(self):
        for n in range(1, 8):
            for heights in product(range(3), repeat=n):
                self.assertEqual(skyline.area(heights), brute(heights), heights)

    def test_registered_layouts_and_answers(self):
        plan = skyline.STUDY.plan()
        self.assertEqual(plan["seed"], skyline.SEED)
        self.assertEqual(len(plan["samples"]), 12)
        ramp = list(range(0, 1_000_000, 1001))
        for n in skyline.SIZES:
            copies = n // len(ramp)
            saw = ramp * copies
            layouts = {}
            for layout in skyline.LAYOUTS:
                text, answer = skyline.generate(n, layout)
                self.assertTrue(text.isascii() and text.endswith(b"\n"))
                self.assertLessEqual(len(text), 2 << 20)
                head, line = text.splitlines()
                self.assertEqual(head, str(n).encode())
                fields = line.split(b" ")
                self.assertTrue(all(len(v) == 6 and v.isdigit() for v in fields))
                heights = list(map(int, fields))
                self.assertEqual(Counter(heights), dict.fromkeys(ramp, copies))
                layouts[layout] = heights
                self.assertEqual(plan["samples"][f"{n}/{layout}"],
                                 dict(stdin=benchmark.sha(text), stdout=benchmark.sha(answer), size=len(text)))
                if layout != "random":
                    # Zeros separate the ramps. The optimum in one occurs halfway up.
                    expected = 500 * 500 * 1001 * (copies if layout == "plateau" else 1)
                    self.assertEqual(answer, f"{expected}\n".encode())
            self.assertEqual(layouts["saw"], saw)
            self.assertEqual(layouts["reverse"], saw[::-1])
            self.assertEqual(layouts["plateau"], sorted(saw))
            for layout in ("plateau", "saw", "reverse"):
                self.assertNotEqual(layouts["random"], layouts[layout])

    def test_native_programs(self):
        samples = [[0], [999999], [0] * 8, [71] * 11, [2, 1, 5, 6, 2, 3], [4, 3, 2, 1, 0],
                   [0, 1, 2, 3, 4], [2, 3, 2, 3, 2], [10, 10, 0, 7, 7, 7, 0],
                   [6, 2, 5, 4, 5, 1, 6], [3, 4, 5, 1, 5, 4, 3]]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = skyline.prepare(root)
            self.assertEqual(set(cases), set(skyline.labels()))
            for label, sample in plan["samples"].items():
                for build in skyline.BUILDS:
                    case = cases[f"{build}/{label}"]
                    self.assertEqual(benchmark.sha(case.stdin), sample["stdin"])
                    self.assertEqual(case.stdout_sha256, sample["stdout"])
            for build in skyline.BUILDS:
                for heights in samples:
                    text = f"{len(heights)}\n{' '.join(map(str, heights))}\n".encode()
                    result = subprocess.run([root / build], input=text, capture_output=True, check=True, timeout=10)
                    self.assertEqual((result.stdout, result.stderr), (f"{brute(heights)}\n".encode(), b""),
                                     (build, heights))
                for bad in (b"0\n", b"262145\n", b"2\n1\n", b"1\n1000000\n", b"1\n-1\n", b"1\n0 1\n"):
                    result = subprocess.run([root / build], input=bad, capture_output=True, timeout=10)
                    self.assertGreater(result.returncode, 0, (build, bad))
                    self.assertEqual(result.stdout, b"")

    def test_unknown_samples(self):
        for args in ((0, "saw"), (1000, "random"), (24000, "other")):
            with self.assertRaises(Invalid):
                skyline.generate(*args)

    def test_schedule(self):
        labels = list(skyline.labels())
        self.assertEqual(len(labels), 48)
        self.assertEqual(len(set(labels)), 48)
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in skyline.trial.CPUS:
            self.assertEqual(Counter(skyline.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(skyline.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, u = a.split("/")
                y, m, v = b.split("/")
                if choices:
                    self.assertEqual((n, u), (m, v))
                    self.assertEqual(y, x.replace("-stack", "-jump"))
                    self.assertNotEqual(x, y)
                else:
                    self.assertEqual(x, y)
                    if n != m:
                        self.assertIn((int(n), int(m)), pairwise(skyline.SIZES))
                        self.assertEqual(u, v)
                    else:
                        self.assertIn((u, v), {("plateau", "saw"), ("saw", "reverse"), ("saw", "random")})
            return set(rows)

        with patch.object(skyline.trial, "contrasts", collect):
            groups = skyline.comparisons(None)
        axes = [groups[k] for k in ("methods", "layouts", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 36, 32])
        self.assertEqual(len(set.union(*axes)), 92)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["layouts"])
