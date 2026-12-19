"""Verify the byte patterns, the two store policies and their emitted loops."""
from collections import Counter
from itertools import groupby, pairwise
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import gates, walk_measure as trial
from collect import Invalid


def decode(raw):
    return bytes((byte >> i) & 1 for byte in raw[2:] for i in range(8))


def oracle(raw):
    output = decode(raw)
    if raw[1]:
        output = bytes(x for x in output if x).ljust(len(output), b"\0")
    changes = sum(a != b for a, b in pairwise(b"\0" + output))
    return pack("<II", sum(output), changes)


class Gates(TestCase):
    def test_patterns_and_answers(self):
        for size, n in enumerate((256, 2048, 16384)):
            for layout in ("periodic", "shuffled"):
                for mode, loop in enumerate(("map", "filter")):
                    with self.subTest(n=n, layout=layout, loop=loop):
                        raw, answer, _ = gates.fixture(n, layout, loop)
                        self.assertEqual(raw[:2], bytes((size, mode)))
                        flags = decode(raw)
                        self.assertEqual(len(flags), n)
                        self.assertEqual(Counter(flags), {0: n // 2, 1: n // 2})
                        self.assertEqual((flags[0], flags[-1]), (0, 1))
                        changes = sum(x != y for x, y in pairwise(flags))
                        self.assertEqual(changes, n // 2 - 1)
                        self.assertEqual((changes + 1) * (4194304 // n) - 1, 2097151)
                        runs = Counter((x, len(list(run))) for x, run in groupby(flags))
                        expected = {(x, length): count * (n // 32) for x in (0, 1)
                                    for length, count in ((1, 4), (2, 2), (3, 1), (5, 1))}
                        self.assertEqual(runs, expected)
                        # The shortest exact repeat divides this power-of-two length.
                        period = 32 if layout == "periodic" else n
                        self.assertEqual(flags, flags[:period] * (n // period))
                        self.assertNotEqual(flags[:period // 2], flags[period // 2:period])
                        self.assertEqual(answer, oracle(raw))

    def test_invalid_dimensions(self):
        for i, value in ((0, 256.0), (0, 512), (1, "ordered"), (2, "mask")):
            args = list(gates.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                gates.fixture(*args)

    def test_comparison_axes(self):
        samples = {gates.label(*args): args for args in gates.SAMPLES}
        self.assertEqual(len(samples), 12)
        axes = dict(sizes=gates.SIZES, layouts=gates.LAYOUTS, loops=gates.LOOPS)
        contrasts = gates.comparisons()
        self.assertEqual(contrasts.keys(), axes.keys())
        for i, (name, axis) in enumerate(axes.items()):
            pairs = contrasts[name]
            self.assertEqual(len(pairs), 8 if i == 0 else 6)
            self.assertEqual(len({tuple(pair) for pair in pairs}), len(pairs))
            for left, right in pairs:
                a, b = samples[left], samples[right]
                self.assertEqual([j for j in range(3) if a[j] != b[j]], [i])
                self.assertEqual(axis.index(b[i]) - axis.index(a[i]), 1)
                x, y = (gates.fixture(*args) for args in (a, b))
                self.assertNotEqual(x[0], y[0])
                self.assertEqual(x[1] == y[1], i == 1)
                self.assertEqual(x[2] == y[2], i != 0)
                if i == 1:
                    self.assertEqual(x[0][:2], y[0][:2])
                elif i == 2:
                    self.assertEqual(x[0][2:], y[0][2:])

    def test_schedule(self):
        study = gates.STUDY
        self.assertTrue(study.isolated_timer)
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:96], second[:96][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 144)
            for arm, count in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = gates.STUDY.prepare(root)
        cls.binary = root / "gates"

    def test_registration(self):
        self.assertEqual(self.plan, gates.STUDY.plan())

    def test_outputs(self):
        for name, case in self.cases.items():
            with self.subTest(case=name):
                self.assertEqual(case.binary, self.binary)
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (oracle(case.stdin), b""))

    def test_unbalanced_patterns(self):
        # A constant answer for the registered pairs would miss bit-order
        # errors. Try the first and last bit, empty and full output too.
        for mode in (0, 1):
            for payload in (bytes(32), b"\1" + bytes(31), bytes(31) + b"\x80", b"\xff" * 32):
                raw = bytes((0, mode)) + payload
                with self.subTest(raw=raw):
                    result = subprocess.run([self.binary], input=raw, capture_output=True, check=True, timeout=10)
                    self.assertEqual((result.stdout, result.stderr), (oracle(raw), b""))

    def test_reject_malformed_parameters(self):
        invalid = [b"", b"\0", bytes(2), bytes((3, 0)) + bytes(32), bytes((0, 2)) + bytes(32)]
        for n in gates.SIZES:
            raw = gates.fixture(n, "periodic", "map")[0]
            invalid.extend((raw[:-1], raw + b"\0"))
        for raw in invalid:
            with self.subTest(length=len(raw), header=raw[:2]):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_static_branches_stores_and_instruction_counts(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        addresses, blocks = {}, {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        self.assertEqual(rodata.read_bytes(), pack("<2Q3I", addresses["map_pass"], addresses["filter_pass"],
                                                   256, 2048, 16384))
        self.assertIn(("mov", "$0x400000,%eax"), blocks["_start"])
        self.assertIn(("div", "%r8d"), blocks["_start"])
        self.assertEqual(blocks["packed"][-1], ("mov", "$0x8,%edx"))
        self.assertRegex(blocks["dispatch"][-1][1], r"^\*0x[0-9a-f]+\(,%r15,8\)$")

        def jump(op, target):
            return op, f"{addresses[target]:x} <{target}>"

        unpack = blocks["unpack"]
        bit = unpack.index(jump("jne", "unpack")) + 1
        self.assertEqual(unpack[-1], jump("jne", "packed"))
        byte = len(blocks["packed"]) + len(unpack) - bit
        fixed = sum(len(blocks[k]) for k in ("_start", "dispatch", "check", "finish"))
        for mode in ("map", "filter"):
            self.assertEqual(addresses[mode] % 64, 0)
            # The unconditional jump skips all alignment instructions.
            entry = blocks[mode + "_pass"]
            self.assertEqual(entry[2], jump("jmp", mode))
            self.assertEqual(blocks[mode], [("cmpb", "$0x0,(%rsi,%rcx,1)"), jump("jne", mode + "_one")])
            zero, one, tail = (blocks[mode + suffix] for suffix in ("_zero", "_one", "_next"))
            self.assertEqual(zero[-1], jump("jmp", mode + "_next"))
            if mode == "map":
                self.assertEqual(zero[:-1], [("movb", "$0x0,(%rdi,%rcx,1)")])
                self.assertEqual(one, [("movb", "$0x1,(%rdi,%rcx,1)")])
            else:
                self.assertEqual(zero[:-1], [])
                self.assertEqual(one, [("movb", "$0x1,(%rdi)"), ("inc", "%rdi")])
            self.assertEqual(tail, [("inc", "%ecx"), ("cmp", "%r8d,%ecx"), jump("jne", mode),
                                    ("dec", "%r11d"), jump("jne", mode + "_pass"), jump("jmp", "check")])
            for n in gates.SIZES:
                for layout in gates.LAYOUTS:
                    raw, _, count = gates.fixture(n, layout, mode)
                    flags = decode(raw)
                    paths = sum(len(one if x else zero) for x in flags)
                    sweep = 3 + (len(blocks[mode]) + 3) * len(flags) + paths + 2
                    total = fixed + bit * n + byte * (len(raw) - 2) + sweep * (4194304 // n)
                    self.assertEqual(count, total + 1 + len(blocks["checksum"]) * n)
