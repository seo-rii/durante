"""Check logical addresses, sweep counts and the static loop bodies."""
from collections import Counter
from itertools import product
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import columns, walk_measure as trial
from collect import Invalid


class Columns(TestCase):
    def test_physical_addresses_and_counts(self):
        for size, n in enumerate((128, 256, 512)):
            passes = 16777216 // (n * n)
            for pad, layout in enumerate(("packed", "padded")):
                row_step = n + pad
                # Any accidental use of padding now changes the sum.
                matrix = [0xffffffff] * (n * row_step)
                for i in range(n):
                    matrix[i * row_step:i * row_step + n] = range(i * n + 1, (i + 1) * n + 1)
                for col, order in enumerate(("row", "column")):
                    outer, inner = (1, row_step) if col else (row_step, 1)
                    indices = [a * outer + b * inner for a, b in product(range(n), repeat=2)]
                    self.assertEqual(len(set(indices)), n * n)
                    self.assertEqual(len(indices) * passes, 16777216)
                    values = [matrix[i] for i in indices]
                    self.assertNotIn(0xffffffff, values)
                    for unroll, loop in enumerate(("scalar", "unrolled")):
                        raw, output, _ = columns.fixture(n, layout, order, loop)
                        self.assertEqual(raw, bytes((size, pad, col, unroll)))
                        lanes = 4 if unroll else 1
                        sums = [sum(values[i::lanes]) for i in range(lanes)]
                        self.assertEqual(output, pack("<Q", passes * sum(sums)))

    def test_invalid_dimensions(self):
        for index, value in ((0, 128.0), (0, 1024), (1, 1), (2, "diagonal"), (3, "double")):
            args = list(columns.SAMPLES[0])
            args[index] = value
            with self.assertRaises(Invalid):
                columns.fixture(*args)

    def test_comparison_axes(self):
        samples = {columns.label(*args): args for args in columns.SAMPLES}
        self.assertEqual(len(samples), 24)
        axes = dict(sizes=columns.SIZES, layouts=columns.LAYOUTS, orders=columns.ORDERS, loops=columns.LOOPS)
        contrasts = columns.comparisons()
        self.assertEqual(contrasts.keys(), axes.keys())
        for i, (name, axis) in enumerate(axes.items()):
            pairs = contrasts[name]
            self.assertEqual(len(pairs), 16 if i == 0 else 12)
            self.assertEqual(len({tuple(p) for p in pairs}), len(pairs))
            for left, right in pairs:
                a, b = samples[left], samples[right]
                self.assertEqual([j for j in range(4) if a[j] != b[j]], [i])
                self.assertEqual(axis.index(b[i]) - axis.index(a[i]), 1)
                x, y = (columns.fixture(*args) for args in (a, b))
                self.assertNotEqual(x[0], y[0])
                self.assertEqual(x[1] == y[1], i != 0)
                if i in (1, 2):
                    self.assertEqual(x[2], y[2])
                elif i == 3:
                    self.assertEqual(x[2] - y[2], 3 * (16777216 - 4194304))

    def test_schedule(self):
        study = columns.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.TRAVERSAL))
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:192], second[:192][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 288)
            for arm, count in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = columns.STUDY.prepare(root)
        cls.binary = root / "columns"

    def test_registration(self):
        self.assertEqual(self.plan, columns.STUDY.plan())

    def test_outputs(self):
        for args in columns.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["columns/" + columns.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (columns.fixture(*args)[1], b""))

    def test_reject_malformed_parameters(self):
        invalid = [bytes(n) for n in (0, 1, 2, 3, 5)]
        for i, count in enumerate((3, 2, 2, 2)):
            for value in (count, 255):
                invalid.append(bytes(i) + bytes([value]) + bytes(3 - i))
        for raw in invalid:
            with self.subTest(raw=raw):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_sweep_code_and_instruction_count(self):
        # The checksum is independent of order. Check the two directions
        # and four separate accumulators in the actual machine code.
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        addresses, blocks = {}, {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
        self.assertEqual(blocks["dispatch"][:6], [
            ("mov", "$0x4,%esi"), ("mov", "%r9d,%edx"), ("test", "%r12d,%r12d"),
            ("cmovne", "%esi,%r9d"), ("cmovne", "%edx,%esi"), ("lea", "(%rsi,%rsi,2),%rbp")])
        self.assertRegex(blocks["dispatch"][-1][1], r"^\*0x[0-9a-f]+\(,%r15,8\)$")
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        self.assertEqual(rodata.read_bytes(), pack("<2Q3I", addresses["scalar_turn"], addresses["unrolled_turn"],
                                                   *columns.SIZES))
        for name, lanes in (("scalar", 1), ("unrolled", 4)):
            self.assertEqual(addresses[name] % 64, 0)
            line = blocks[name + "_line"]
            self.assertEqual(line[2][0], "jmp")
            self.assertTrue(line[2][1].endswith(f"<{name}>"))
            body = blocks[name]
            locations = ("(%rdi)", "(%rdi,%rsi,1)", "(%rdi,%rsi,2)", "(%rdi,%rbp,1)")
            totals = ("%rax", "%rbx", "%r13", "%r14")
            for i in range(lanes):
                expected = [("mov", locations[i] + ",%edx"), ("add", "%rdx," + totals[i])]
                self.assertEqual(body[2 * i:2 * i + 2], expected)
            self.assertEqual(body[2 * lanes:2 * lanes + 2], [
                ("lea", f"(%rdi,%rsi,{lanes}),%rdi"), ("sub", f"${hex(lanes)},%ecx")])
            inner = 2 * lanes + 3
            self.assertEqual(len(body), inner + 6)
            self.assertEqual(body[inner], ("add", "%r9,%r11"))
            for i, target in ((inner - 1, name), (inner + 2, name + "_line"), (inner + 4, name + "_turn")):
                self.assertEqual(body[i][0], "jne")
                self.assertTrue(body[i][1].endswith(f"<{target}>"))
            for n in columns.SIZES:
                passes = 16777216 // (n * n)
                lines = n * passes
                fixed = sum(len(blocks[k]) for k in ("_start", "dispatch", "finish")) + 1
                setup = n * (len(blocks["fill_row"]) + len(blocks["fill"]) - 5) + n * n * 5
                # Only the first three instructions of the line prologue
                # execute. Its jump skips any alignment padding.
                total = fixed + setup + (len(blocks[name + "_turn"]) + 2) * passes
                total += 6 * lines + inner * (16777216 // lanes)
                self.assertEqual(columns.fixture(n, "packed", "row", name)[2], total)
