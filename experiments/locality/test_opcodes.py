"""Check the arithmetic, opcode frequencies and four dispatch builds."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import opcodes as study
from collect import Invalid


REGISTERED = {
    32768: (1898845704, 1285612272),
    524288: (2747011528, 1062686759),
    3145728: (4062732047, 2959988717),
}

# Exercise each operation on a word with the high bit set and four distinct bytes.
SINGLE = (0x27e347a8, 0x2c0e684a, 0xbf258bcf, 0xd5e6f7c4,
          0x1c8053fa, 0x76543210, 0x89ab4444, 0xefcdab89)
TINY = tuple((1, 0x89abcdef, str(i).encode(), y) for i, y in enumerate(SINGLE)) + (
    (1, 0xffffffff, b"0", 0x9e3779b8), (1, 0, b"4", 0x92d4860b),
    (1, 0, b"5", 0xffffffff), (1, 1 << 25, b"3", 1),
    (2, 0xffffffff, b"7", 0xffffffff), (96, 1, b"3", 1),
    # Carry state across both passes. Resetting it would leave 0xffffffff.
    (2, 0, b"5", 0), (2, 1, b"023", 3345622449),
)


class Opcodes(TestCase):
    def test_single_operations_wrap_and_carry_between_passes(self):
        for repeats, initial, tape, expected in TINY:
            self.assertEqual(study.answer(repeats, initial, tape), expected, (repeats, initial, tape))

    def test_invalid_inputs(self):
        for args in ((0, 0, b"0"), (97, 0, b"0"), (1, -1, b"7"), (1, 2**32, b"0"),
                     (True, 0, b"0"), (1, False, b"0"), (1, 1, b""), (1, 1, b"/"),
                     (1, 1, b"08"), (1, 1, b"0" * 32769), (1, 0, "0")):
            with self.assertRaises(Invalid):
                study.answer(*args)
        for args in ((0, "shuffled"), (32768.0, "repeating"), (32768, "unknown")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_same_byte_frequencies_and_work_at_each_size(self):
        self.assertEqual(study.SAMPLES, tuple(product(REGISTERED, ("repeating", "shuffled"))))
        tapes = {}
        for n, order in study.SAMPLES:
            raw, output = study.generate(n, order)
            repeats, initial, code = raw.split()
            self.assertEqual(int(initial), 0x89abcdef)
            self.assertEqual(len(code), 32768)
            self.assertEqual(int(repeats) * len(code), n)
            self.assertEqual(Counter(code), dict.fromkeys(b"01234567", 4096))
            self.assertEqual(tapes.setdefault(order, code), code)
            self.assertLess(len(raw), 1 << 20)
            self.assertEqual(output, f"{REGISTERED[n][int(order == 'shuffled')]}\n".encode())
        self.assertEqual(tapes["repeating"], b"01234567" * 4096)
        self.assertNotEqual(tapes["shuffled"], tapes["repeating"])

    def test_schedule_and_comparison_axes(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(case, arm): n for case in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = (study.schedule(cpu) for cpu in study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:192][::-1] + a[192:240][::-1] + a[240:][::-1])

        def collect(_, pairs, *, choices=False):
            items = list(pairs)
            self.assertEqual(len(set(items)), len(items))
            for left, right in items:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(items)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for compiler in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][compiler],
                             {(f"{compiler}-switch/{n}/{o}", f"{compiler}-table/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/repeating", f"{b}/{n}/shuffled")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for repeats, initial, tape, answer in TINY:
            cases.append((f"{repeats} {initial} ".encode() + tape + b"\n", f"{answer}\n".encode()))
        bad = [b"", b"1 0", b"0 0 1", b"97 0 0", b"+1 0 0", b"1 -1 0", b"1 4294967296 1",
               b"1 0 /", b"1 0 08", b"1 1 0 1", b"1 0 " + b"0" * 32769]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for build, cmd in study.COMMANDS.items():
                subprocess.run([*cmd, "-o", root / build], cwd=study.model.HERE, check=True)
                for raw, answer in cases:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (0, answer, b""), (build, raw[:40]))
                for raw in bad:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, (build, raw[:40]))
                    self.assertEqual(run.stdout, b"")
