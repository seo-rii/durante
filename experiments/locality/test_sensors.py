"""Check the integer oracle, both loop orders and the sensor comparison matrix."""
from collections import Counter
from fractions import Fraction
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import sensors
from collect import Invalid


# Indexed by the sample order. These were computed one channel at a
# time by halving a fixed-point level after adding each scaled reading.
ANSWERS = (
    5_803_137_256, 24_390_986_706_265_274, 766_957_423, 3_224_450_936_912_102,
    23_212_084_843, 97_559_870_348_377_240, 3_068_114_225, 12_912_076_894_940_560,
    69_637_992_270, 292_687_442_447_750_694, 9_204_701_893, 38_735_850_470_702_943,
)
INVALID = ((0, 1, 1, 0), (3_145_729, 1, 1, 0), (1, 0, 1, 0), (33, 33, 1, 0),
           (1, 1, 0, 0), (33, 1, 33, 0), (31, 2, 8, 0), (1, 1, 1, -1), (1, 1, 1, 2**32))


def reference(n, channels, window, seed):
    """Use rational arithmetic on short traces and index readings directly."""
    total = Fraction(0)
    for first in range(0, n, channels * window):
        levels = []
        for channel in range(channels):
            level = Fraction(0)
            for i in range(first + channel, first + channel + channels * window, channels):
                x = ((seed + 0x9E3779B9 * i) % 2**32) // 2**20
                level = (level + x) / 2
            levels.append(level)
        total += max(levels)
    result = total * 2**window
    assert result.denominator == 1
    return result.numerator


def examples():
    yield 1, 1, 1, 0
    yield 1, 1, 1, 2**32 - 1
    yield 3, 1, 3, 2**20 - 1
    yield 2, 2, 1, 2**20
    yield 105, 5, 7, 0
    yield 7 * 31 * 32, 31, 32, 2**32 - 1
    yield 3 * 32 * 32, 32, 32, 17


def wire(args):
    return ("%d %d %d %d\n" % args).encode("ascii")


class Sensors(TestCase):
    def test_exact_smoothing_and_bounds(self):
        self.assertEqual(sensors.total_peaks(1, 1, 1, 2**32 - 1), 4095)
        for args in examples():
            self.assertEqual(sensors.total_peaks(*args), reference(*args), args)
        for args in INVALID:
            with self.assertRaises(Invalid):
                sensors.total_peaks(*args)

    def test_samples(self):
        self.assertEqual(sensors.SAMPLES, tuple(product((262_144, 1_048_576, 3_145_728), (4, 32), (8, 32))))
        for args, expected in zip(sensors.SAMPLES, ANSWERS, strict=True):
            data, answer = sensors.generate(*args)
            self.assertEqual(data, wire((*args, 0x561234AB)))
            self.assertEqual(answer, f"{expected}\n".encode("ascii"))
        for args in ((1024, 4, 8), (262144, 2, 8), (262144, 4, 1)):
            with self.assertRaises(Invalid):
                sensors.generate(*args)

    def test_schedule_and_comparisons(self):
        labels = set(sensors.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(sensors.schedule, sensors.trial.CPUS)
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
                    self.assertEqual(left.replace("-series/", "-batched/"), right)
                else:
                    self.assertEqual(x[0], y[0])
            return set(pairs)

        with patch.object(sensors.trial, "contrasts", collect):
            groups = sensors.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(methods=24, channels=24, windows=24, sizes=32))
        self.assertEqual(len(set.union(*groups.values())), 104)
        for name, index, levels in (("channels", 2, sensors.CHANNELS), ("windows", 3, sensors.WINDOWS),
                                    ("sizes", 1, sensors.SIZES)):
            self.assertEqual({(a.split("/")[index], b.split("/")[index]) for a, b in groups[name]},
                             set(pairwise(map(str, levels))))

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_all_binaries(self):
        cases = [(wire((*args, sensors.SEED)), expected)
                 for args, expected in zip(sensors.SAMPLES, ANSWERS, strict=True)]
        cases.extend((wire(args), reference(*args)) for args in examples())
        bad = [wire(args) for args in INVALID] + [b"", b"1 1 1", b"1 1 1 0 extra"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            sensors.trial.prepare(root, ("sensors.cpp",), sensors.COMMANDS, ())
            for build in sensors.BUILDS:
                for data, answer in cases:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr),
                                     (0, f"{answer}\n".encode("ascii"), b""), (build, data))
                for data in bad:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, (build, data))
                    self.assertEqual(run.stdout, b"")
