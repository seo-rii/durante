"""Check positive subset sums and the alignment controls on identical input costs."""
from collections import Counter
from itertools import combinations, pairwise, product
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, reach
from collect import Invalid


def sums(weights):
    return {sum(group) for size in range(len(weights) + 1) for group in combinations(weights, size)}


def brute(limit, weights):
    return sum(0 < total <= limit for total in sums(weights))


class Reach(TestCase):
    def test_oracle_on_every_short_list(self):
        for n in range(5):
            for weights in product((0, 1, 2, 63, 64, 65), repeat=n):
                totals = sums(weights)
                for limit in (0, 1, 2, 62, 63, 64, 65, 66, 127, 128, 129, 259, 260):
                    expected = sum(0 < total <= limit for total in totals)
                    self.assertEqual(reach.count(limit, weights), expected, (limit, weights))

    def test_alignment_and_order(self):
        previous = {}
        for limit in reach.SIZES:
            by_layout = {}
            answers = {}
            sizes = set()
            for layout in reach.LAYOUTS:
                text, answer = reach.generate(limit, layout)
                sizes.add(len(text))
                self.assertTrue(text.isascii() and text.endswith(b"\n"))
                header, line = text.splitlines()
                self.assertEqual(header, f"448 {limit}".encode())
                fields = line.split(b" ")
                self.assertTrue(all(len(w) == 4 and w.isdigit() for w in fields))
                weights = list(map(int, fields))
                self.assertEqual(len(weights), 448)
                self.assertEqual(sum(weights), 473088)
                self.assertLessEqual(max(weights), limit)
                self.assertLess(sum(limit + 1 - w for w in weights), 30_000_000)
                by_layout[layout] = weights
                answers[layout] = int(answer)
                self.assertEqual(previous.setdefault(layout, weights), weights)
            self.assertEqual(len(sizes), 1)
            aligned, skew, mixed, grouped = (by_layout[k] for k in ("aligned", "skew", "mixed", "grouped"))
            self.assertEqual(Counter(aligned), {64 * k: 14 for k in range(1, 33)})
            self.assertEqual(Counter(skew), {64 * k + d: 7 for k in range(1, 33) for d in (-1, 1)})
            for a, s, m in zip(aligned, skew, mixed, strict=True):
                self.assertEqual(abs(a - s), 1)
                self.assertEqual(m, s if a % 128 == 0 else a)
            self.assertEqual(grouped, [w for w in mixed if w % 64 == 0] + [w for w in mixed if w % 64])
            for weights, changes in ((mixed, 218), (grouped, 1)):
                self.assertEqual(sum(bool(a % 64) != bool(b % 64) for a, b in pairwise(weights)), changes)
            self.assertEqual(answers["aligned"], limit // 64)
            self.assertLess(answers["aligned"], answers["mixed"])
            self.assertEqual(answers["grouped"], answers["mixed"])
            self.assertLess(answers["mixed"], answers["skew"])
            self.assertLess(answers["skew"], limit)

    def test_programs(self):
        samples = [
            (0, []), (0, [0, 1]), (1, [0]), (1, [1, 1]), (5, [1]), (63, [1, 62, 63, 64]),
            (64, [1, 63]), (65, [0, 32, 32, 1]), (66, [65, 66, 67]),
            (127, [63, 64, 65]), (128, [64]), (129, [64, 64, 1, 2]), (130, [63, 65, 65]),
            (193, [1, 31, 32, 33, 63, 64, 65, 127, 128, 129]), (65599, [65599, 32768, 32831]),
        ]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = reach.prepare(root)
            self.assertEqual(set(cases), set(reach.labels()))
            self.assertEqual(len(plan["samples"]), 12)
            self.assertEqual(plan["seed"], reach.SEED)
            for label, sample in plan["samples"].items():
                for build in reach.BUILDS:
                    case = cases[f"{build}/{label}"]
                    self.assertEqual(benchmark.sha(case.stdin), sample["stdin"])
                    self.assertEqual(case.stdout_sha256, sample["stdout"])
            valid = [(f"{len(w)} {limit}\n{' '.join(map(str, w))}\n".encode(), f"{brute(limit, w)}\n".encode())
                     for limit, w in samples]
            valid.extend(reach.generate(8191, layout) for layout in reach.LAYOUTS)
            for build in reach.BUILDS:
                for text, answer in valid:
                    p = subprocess.run([root / build], input=text, capture_output=True, check=True, timeout=10)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text[:50]))
                for bad in (b"", b"0 -1", b"-1 64", b"1 1 -1", b"1 1", b"1 2 1 1", b"1 3 4x",
                            b"449 0 " + b"0 " * 449, b"0 65600", b"1 0 65600"):
                    p = subprocess.run([root / build], input=bad, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, bad))
                    self.assertEqual(p.stdout, b"")

    def test_unknown_layout_or_size(self):
        for args in ((8191, "other"), (0, "aligned"), (8192, "skew")):
            with self.assertRaises(Invalid):
                reach.generate(*args)

    def test_schedule_and_pairs(self):
        labels = set(reach.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in reach.trial.CPUS:
            self.assertEqual(Counter(reach.schedule(cpu)), expected)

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
                    self.assertEqual(y, x.replace("-byte", "-word"))
                    self.assertNotEqual(x, y)
                else:
                    self.assertEqual(x, y)
                    if n != m:
                        self.assertIn((int(n), int(m)), pairwise(reach.SIZES))
                        self.assertEqual(u, v)
                    else:
                        self.assertIn((u, v), {("aligned", "skew"), ("aligned", "mixed"), ("mixed", "grouped")})
            return set(rows)

        with patch.object(reach.trial, "contrasts", collect):
            groups = reach.comparisons(None)
        axes = [groups[k] for k in ("methods", "layouts", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 36, 32])
        self.assertEqual(len(set.union(*axes)), 92)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["layouts"])
