"""Check distances, both load orders and the static instruction budget."""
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

from . import stages, walk_measure as trial
from collect import Invalid


class Stages(TestCase):
    def test_prefix_maxima(self):
        for lag, width, order in product((1, 2, 4, 8), (4, 8), ("first", "second")):
            raw, output, _ = stages.fixture(lag, width, order)
            self.assertEqual(raw, bytes((lag.bit_length() - 1, width == 8, order == "second")))
            scale = 0x800001 if width == 4 else 0x80000000000001
            # The first eight cells hold zero seeds. Poison all output
            # cells and the gap so premature reads cannot go unnoticed.
            table = [0] * 8 + [None] * 520 + [(i ^ 15) * scale for i in range(512)]
            for i in range(512):
                a, b = 8 + i - lag, 528 + i
                if order == "second":
                    a, b = b, a
                table[8 + i] = max(table[a], table[b])
            self.assertEqual(output, pack("<512I" if width == 4 else "<512Q", *table[8:520]))

    def test_invalid_dimensions(self):
        for args in ((True, 4, "first"), (3, 4, "second"), (2, 4.0, "second"),
                     (1, 2, "first"), (1, 8, "other")):
            with self.assertRaises(Invalid):
                stages.fixture(*args)

    def test_comparisons(self):
        samples = {stages.label(*args): args for args in stages.SAMPLES}
        self.assertEqual(len(samples), 16)
        pairs = stages.comparisons()
        self.assertEqual(set(pairs), {"lags", "widths", "orders"})
        for i, key in enumerate(("lags", "widths", "orders")):
            self.assertEqual(len(pairs[key]), 12 if i == 0 else 8)
            self.assertEqual(len({tuple(row) for row in pairs[key]}), len(pairs[key]))
            for left, right in pairs[key]:
                a, b = samples[left], samples[right]
                self.assertEqual([j for j in range(3) if a[j] != b[j]], [i])
                self.assertEqual(a[i], (1, 4, "first")[i])
                x, y = stages.fixture(*a), stages.fixture(*b)
                self.assertNotEqual(x[0], y[0])
                self.assertEqual(x[1] == y[1], i == 2)
                self.assertEqual(x[2], y[2])

    def test_schedule(self):
        study = stages.STUDY
        self.assertTrue(study.isolated_timer)
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:128], second[:128][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 192)
            for arm, count in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = stages.STUDY.prepare(root)
        cls.binary = root / "stages"

    def test_registration(self):
        self.assertEqual(self.plan, stages.STUDY.plan())

    def test_outputs(self):
        for args in stages.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["stages/" + stages.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (stages.fixture(*args)[1], b""))

    def test_reject_malformed_parameters(self):
        invalid = [bytes(n) for n in (0, 1, 2, 4)]
        for i, count in enumerate((4, 2, 2)):
            for value in (count, 255):
                invalid.append(bytes(i) + bytes([value]) + bytes(2 - i))
        for raw in invalid:
            with self.subTest(raw=raw):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump"), "requires GNU binutils")
    def test_loop_and_instruction_count(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        addresses, blocks = {}, {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)

        # Swapping the two loads has no effect on stdout. Check the
        # actual index exchange and the addressing modes at both widths.
        self.assertEqual(blocks["_start"][9:21], [
            ("movzbl", "(%rsi),%ecx"), ("mov", "$0x1,%eax"), ("shl", "%cl,%eax"),
            ("mov", "$0x8,%r8d"), ("sub", "%eax,%r8d"), ("mov", "$0x210,%r9d"),
            ("mov", "%r8d,%edx"), ("cmpb", "$0x0,0x2(%rsi)"), ("cmovne", "%r9d,%r8d"),
            ("cmovne", "%edx,%r9d"), ("movzbl", "0x1(%rsi),%r15d"), ("mov", "$0x2000,%r10d")])
        for name, width, a, b in (("narrow", 4, "%eax", "%ebx"), ("wide", 8, "%rax", "%rbx")):
            self.assertEqual(addresses[name] % 64, 0)
            turn = blocks[name + "_turn"]
            self.assertEqual(turn[:3], [("mov", "%r8d,%esi"), ("mov", "%r9d,%edx"), ("mov", "$0x8,%ecx")])
            self.assertEqual(turn[3][0], "jmp")
            self.assertTrue(turn[3][1].endswith(f"<{name}>"))
            body = blocks[name]
            self.assertEqual(body[:9], [
                ("mov", f"(%rdi,%rsi,{width}),{a}"), ("mov", f"(%rdi,%rdx,{width}),{b}"),
                ("cmp", f"{b},{a}"), ("cmovb", f"{b},{a}"), ("mov", f"{a},(%rdi,%rcx,{width})"),
                ("inc", "%esi"), ("inc", "%edx"), ("inc", "%ecx"), ("cmp", "$0x208,%ecx")])
            self.assertEqual(body[10], ("dec", "%r10d"))
            fill = blocks[name + "_fill"]
            self.assertEqual(fill[-2], ("cmp", "$0x200,%ecx"))
            for branch, target in ((fill[-1], name + "_fill"), (body[9], name), (body[11], name + "_turn")):
                self.assertEqual(branch[0], "jne")
                self.assertTrue(branch[1].endswith(f"<{target}>"))
            self.assertEqual(body[-1][0], "jmp")
            self.assertTrue(body[-1][1].endswith("<finish>"))
            # Count only the four executed instructions before the
            # aligned loop. Each trip through the back edge skips padding.
            total = sum(len(blocks[k]) for k in ("_start", name + "_init", "finish")) + len(body[12:])
            total += 512 * len(fill) + 8192 * (4 + 512 * len(body[:10]) + len(body[10:12]))
            for lag, order in product(stages.LAGS, stages.ORDERS):
                self.assertEqual(stages.fixture(lag, width, order)[2], total)
