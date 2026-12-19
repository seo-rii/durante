"""Check the link sequence, guard dispatch and number of instructions."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import barriers, walk_measure as trial
from collect import Invalid


class Barriers(TestCase):
    def test_cycles_and_visits(self):
        # Traverse every actual link, including the closing one, instead
        # of assuming the repeated permutation always returns in N steps.
        for i, n in enumerate((64, 512, 4096, 16384, 65536, 262144)):
            for j, layout in enumerate(("ordered", "shuffled")):
                a, b = (1, 1) if j == 0 else (1664525, 1013904223)
                links = [(a * k + b) & (n - 1) for k in range(n)]
                line = checksum = visits = laps = 0
                while visits < 1048576:
                    start = line
                    line = links[line]
                    checksum = (33 * checksum + 8 * line) & 0xffffffff
                    hops = 1
                    while line != start and hops <= n:
                        line = links[line]
                        hops += 1
                    self.assertEqual((line, hops), (start, n))
                    checksum ^= 8 * line
                    line = (line + 1) & (n - 1)
                    visits += hops
                    laps += 1
                self.assertEqual(visits, 1048576)
                for k, mode in enumerate(("plain", "checked")):
                    raw, answer, count = barriers.fixture(n, layout, mode)
                    self.assertEqual(raw, bytes((i, j, k)))
                    self.assertEqual(answer, pack("<II", 8 * line, checksum))
                    self.assertEqual(count, 2621483 + 10 * laps + (visits - laps) * (3 + 2 * k))

    def test_invalid_dimensions(self):
        for i, value in ((0, 64.0), (0, 1024), (1, None), (2, "unchecked")):
            args = list(barriers.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                barriers.fixture(*args)

    def test_comparison_axes(self):
        rows = {barriers.label(*args): args for args in barriers.SAMPLES}
        self.assertEqual(len(rows), 24)
        axes = dict(layouts=(1, 12, 1), guards=(2, 12, 1), sizes=(0, 20, 1), extremes=(0, 4, 5))
        contrasts = barriers.comparisons()
        self.assertEqual(contrasts.keys(), axes.keys())
        for key, pairs in contrasts.items():
            i, count, distance = axes[key]
            axis = (barriers.ACTIVE, barriers.LAYOUTS, barriers.GUARDS)[i]
            self.assertEqual(len(pairs), count)
            self.assertEqual(len({frozenset(pair) for pair in pairs}), count)
            for left, right in pairs:
                a, b = rows[left], rows[right]
                self.assertEqual([j for j in range(3) if a[j] != b[j]], [i])
                self.assertEqual(axis.index(b[i]) - axis.index(a[i]), distance)
                x, y = (barriers.fixture(*args) for args in (a, b))
                self.assertNotEqual(x[0], y[0])
                self.assertEqual(x[1] == y[1], i == 2)
                if i == 2:
                    self.assertEqual(y[2] - x[2], 2 * (1048576 - 1048576 // a[0]))
                elif i == 1:
                    self.assertEqual(x[2], y[2])

    def test_schedule(self):
        study = barriers.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients["base"], trial.CONTROL)
        self.assertNotEqual(study.clients["plus"], trial.CONTROL)
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:192], second[:192][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 288)
            for arm, n in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), n))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = barriers.STUDY.prepare(root)
        cls.binary = root / "barriers"

    def test_registration(self):
        self.assertEqual(self.plan, barriers.STUDY.plan())

    def test_outputs(self):
        for args in barriers.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["barriers/" + barriers.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (barriers.fixture(*args)[1], b""))

    def test_reject_malformed_parameters(self):
        for raw in (b"", bytes(1), bytes(2), bytes(4), bytes([6, 0, 0]), bytes([0, 2, 0]),
                    bytes([0, 0, 2]), b"\xff\0\0", b"\0\xff\0", b"\0\0\xff"):
            result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_dispatch_and_inner_loop(self):
        # Both paths give the same answer. Check the actual jump targets
        # and register choices as well as the instruction-count formula.
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        addresses, blocks = {}, {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
        for name, count in dict(_start=27, fill=10, begin=3, finish=12).items():
            self.assertEqual(len(blocks[name]), count)
        self.assertEqual(blocks["fill"][-2], ("cmp", "$0x40000,%edx"))
        self.assertRegex(blocks["begin"][-1][1], r"^\*0x[0-9a-f]+\(,%r9,8\)$")
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        self.assertEqual(rodata.read_bytes(), pack("<2Q10I", addresses["plain_round"], addresses["checked_round"],
                                                   *barriers.ACTIVE, 1, 1, 1664525, 1013904223))
        for mode in barriers.GUARDS:
            self.assertEqual(addresses[mode] % 64, 0)
            jump = blocks[mode + "_round"][4]
            self.assertEqual(jump[0], "jmp")
            self.assertTrue(jump[1].endswith(f"<{mode}>"))
            ops = blocks[mode]
            if mode == "checked":
                self.assertEqual(ops[0], ("cmp", "%r11d,%edi"))
                self.assertEqual(ops[1][0], "jae")
                self.assertTrue(ops[1][1].endswith("<invalid>"))
                ops = ops[2:]
            self.assertEqual(len(ops), 9)
            self.assertEqual(ops[:2], [("mov", "(%rsi,%rdi,8),%edi"), ("cmp", "%edx,%edi")])
            self.assertEqual(ops[3:7], blocks["plain"][3:7])
            for i, op, dest in ((2, "jne", mode), (7, "jne", mode + "_round"), (8, "jmp", "finish")):
                self.assertEqual(ops[i][0], op)
                self.assertTrue(ops[i][1].endswith(f"<{dest}>"))
