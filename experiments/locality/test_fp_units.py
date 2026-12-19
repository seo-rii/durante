"""Check the floating-point controls with an independent arithmetic path."""
from itertools import product
from math import sqrt
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack, unpack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import assembly_clock, fp_units
from collect import Invalid


def float_reference(fmt, family, dependency, operation):
    """Round at instruction boundaries, then verify the odd iteration repeats."""
    single = fmt.endswith("s")

    def cast(x):
        return unpack("<f", pack("<f", x))[0] if single else x

    def arithmetic(x):
        if operation == "mul":
            return x * (0.625 if family == "div" else 0.5625)
        return x / 1.625 if family == "div" else sqrt(x)

    values = []
    for reg in range(4):
        for lane in range(4 if single else 2):
            x = 2.25 + reg / 4 + lane / 16
            active = (reg == 0 or dependency == "four") and (lane == 0 or fmt.startswith("p"))
            if active:
                for i in range(257):
                    bias = (1.125, 1.1875, 1.3125, 1.4375)[lane] + 0.5 * (i % 2)
                    for _ in range(4 if dependency == "serial" else 1):
                        if operation == "special" and x in (2, 4):
                            raise AssertionError("power-of-two operand")
                        value = cast(arithmetic(x))
                        x = cast(value + bias)
                        if not (1 <= value < 8 and 2 <= x < 8):
                            raise AssertionError("out-of-range operand")
                    if i == 254:
                        previous = x
                if x != previous:
                    raise AssertionError("state still changing after 256 iterations")
            values.append(x)
    n = 1_048_577
    return pack("<16fQ" if single else "<8dQ", *values, n * (n + 1) // 2)


class FloatingPoint(TestCase):
    def test_dispatch_and_answers(self):
        requests = [bytes(row) for row in product(b"0123", b"01", b"01", b"01")]
        answers = set()
        for i, args in enumerate(fp_units.SAMPLES):
            with self.subTest(args=args):
                raw, answer, count = fp_units.fixture(*args)
                self.assertEqual(raw, requests[i])
                bits = int.from_bytes(raw, "little") ^ 0x30303030
                self.assertEqual(((bits * 0x08040201) & 0xffffffff) >> 24, i)
                self.assertEqual(count, 12_582_971)
                self.assertEqual(answer, float_reference(*args))
                answers.add(answer)
        self.assertEqual(len(answers), 32)

    def test_ties_and_binade_boundaries(self):
        for unit in (1 << 23, 1 << 52):
            for start, step in ((unit, 1), (2 * unit, 2), (4 * unit, 4)):
                self.assertEqual(fp_units.rounded(2 * start + step, 2, unit), start)
                self.assertEqual(fp_units.rounded(2 * start + 3 * step, 2, unit), start + 2 * step)
                self.assertEqual(fp_units.rounded(4 * start - step, 2, unit), 2 * start)

    def test_pairs_change_only_one_bit(self):
        index = {fp_units.label(*args): i for i, args in enumerate(fp_units.SAMPLES)}
        pairs = fp_units.comparisons()
        bits = dict(widths=16, precision=8, families=4, dependencies=2, operations=1)
        self.assertEqual(set(pairs), set(bits))
        for key, bit in bits.items():
            self.assertCountEqual([name for pair in pairs[key] for name in pair], list(index))
            for first, second in pairs[key]:
                self.assertEqual(index[first] & bit, 0)
                self.assertEqual(index[first] ^ index[second], bit)

    def test_reject_unknown_fields(self):
        for i, value in enumerate(("avx", "sub", "two", "special\n")):
            args = list(fp_units.SAMPLES[0])
            args[i] = value
            with self.subTest(field=i), self.assertRaises(Invalid):
                fp_units.fixture(*args)


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        study = assembly_clock.study(fp_units, None, None, None, None)
        _, cls.cases = study.prepare(Path(root.name))
        cls.binary = next(iter(cls.cases.values())).binary

    def test_static_elf(self):
        for args in fp_units.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["fp_units/" + fp_units.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual(result.stdout, fp_units.fixture(*args)[1])
                self.assertEqual(result.stderr, b"")

    def test_bad_input(self):
        for raw in (b"", b"000", b"0000\n", b"4000", b"0200", b"0020", b"0002", b"\xff000"):
            with self.subTest(raw=raw):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump"), "requires objdump")
    def test_matched_instructions(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*([0-9a-f]+):\s+(\w+)", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        self.assertEqual([op for _, op in blocks["_start"]].index("jmp") + 1, 31)
        self.assertEqual(len(blocks["finish"]), 15)
        loops = [v for k, v in blocks.items() if k.startswith("loop")]
        positions = {}
        for args, block in zip(fp_units.SAMPLES, loops, strict=True):
            fmt, family, _, operation = args
            arithmetic = ("mul" if operation == "mul" else family) + fmt
            expected = [arithmetic, "add" + fmt] * 4 + ["xorps", "add", "dec", "jne", "jmp"]
            self.assertEqual([op for _, op in block[:13]], expected)
            offsets = [int(addr, 16) % 64 for addr, _ in block[:13]]
            self.assertEqual(offsets[0], 0)
            self.assertEqual(offsets, positions.setdefault(fmt, offsets))
