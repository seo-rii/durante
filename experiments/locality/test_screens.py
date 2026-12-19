"""Check the image filter against explicit windows and the four-build study contract."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import screens as study
from collect import Invalid


ANSWERS = {
    256: b"4176621989856 2052701350549441800\n",
    512: b"8352101577636 8209679371466575584\n",
    1024: b"16678054841088 14340562078657398908\n",
}


def brute(h, w, k, seed):
    """Generate the actual pixels and sum each vertical window from scratch."""
    values = [1 + (((seed ^ i) * 2654435769 >> 24) & 255) for i in range(2 * max(h, w))]
    image = [[values[2 * y] * values[2 * x + 1] for x in range(w)] for y in range(h)]
    filtered = [sum(line[x] for line in image[t:t + k]) for t in range(h - k + 1) for x in range(w)]
    return sum(filtered), sum(i * value for i, value in enumerate(filtered, 1)) & (2**64 - 1)


class Screens(TestCase):
    def test_edges_and_interior_pixels(self):
        self.assertEqual(study.checksums(3, 2, 2, 0), (92232, 283260))
        for h, w, seed in product(range(1, 11), (1, 2, 3, 8, 17), (0, 1, study.SEED, 2**32 - 1)):
            for k in range(1, h + 1):
                self.assertEqual(study.checksums(h, w, k, seed), brute(h, w, k, seed), (h, w, k, seed))

    def test_unknown_samples_and_invalid_shapes(self):
        for args in ((1, 1, 0, 0), (2, 1, 3, 0), (1, 0, 1, 0), (4097, 1, 1, 0), (1, 1025, 1, 0),
                     (1, 1, 1, -1), (1, 1, 1, 2**32), (True, 1, 1, 1), (1, 1, 1.0, 0), (1, 1, 1, False)):
            with self.assertRaises(Invalid):
                study.checksums(*args)
        for args in ((256.0, "packed"), (1024, "wide"), (257, "padded")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_padded_source_keeps_the_same_pixels(self):
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("packed", "padded"))))
        for n, expected in ANSWERS.items():
            for pad, order in enumerate(("packed", "padded")):
                raw = f"4096 {n} 257 {pad} 1973021715\n".encode()
                self.assertEqual(study.generate(n, order), (raw, expected))

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["height"], plan["window"], plan["padding"], plan["seed"]),
                         (4096, 257, [0, 1], 1973021715))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in study.SAMPLES})
        for n, order in study.SAMPLES:
            raw, answer = study.generate(n, order)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(raw), size=len(raw),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_build_and_input_comparisons(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), {(label, arm): count for label in labels for arm, count in
                                      (("native", 8), ("base", 2), ("plus", 2))})
        self.assertEqual(b, a[:192][::-1] + a[192:240][::-1] + a[240:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(rows)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-column/{n}/{o}", f"{c}-row/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/packed", f"{b}/{n}/padded")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for h, w, k, seed in ((1, 1, 1, 0), (13, 1, 5, 8), (1, 9, 1, 0), (5, 6, 5, 1), (6, 17, 2, 2**32 - 1)):
            total, weighted = brute(h, w, k, seed)
            for pad in (0, 1):
                raw = f"{h} {w} {k} {pad} {seed}\n".encode()
                cases.append((raw, f"{total} {weighted}\n".encode()))
        invalid = (b"", b"1 2 1 0", b"1 2 1 0 0 extra", b"1 2 1 0 0x11", b"+1 1 1 1 1", b"1 2 1 1 -1",
                   b"0 2 1 0 0", b"1 0 1 0 0", b"2 1 3 0 0", b"2 2 0 0 0", b"1 1 1 2 0", b"1 1 1 1 4294967296",
                   b"4097 1 1 1 0", b"1 1025 1 0 1")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("screens.cpp", "screens.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in invalid:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
