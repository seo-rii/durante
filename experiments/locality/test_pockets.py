"""The active lines change while setup, instruction count and hop count stay fixed."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import pockets, walk_measure as trial
from collect import Invalid


class Pockets(TestCase):
    def test_reachable_lines_and_partial_turn(self):
        # Reconstruct the physical table in ascending line order, independently
        # of the closed form used to generate expected outputs.
        n = 262144
        lines = [None] * n
        for address in range(n):
            x = address * 215753 % n
            ordinal = ((x ^ (x // 512)) * 171109) % n
            self.assertIsNone(lines[ordinal])
            lines[ordinal] = address
        self.assertEqual(lines[:2], [0, n - 1])
        hops = 1071693
        for i, active in enumerate((64, 256, 1024, 4096, 16384, n)):
            keys = lines[:active]
            self.assertEqual((len(set(keys)), min(keys), max(keys)), (active, 0, n - 1))
            total = sum(j % active + 1 for j in range(hops)) & 0xffffffff
            tail = hops % active
            self.assertNotEqual(tail, 0)
            for j, (layout, line) in enumerate((("nearby", tail), ("scattered", keys[tail]))):
                for k, latch in enumerate(("register", "stack")):
                    self.assertEqual(pockets.fixture(active, layout, latch),
                                     (f"{i}{j}{k}".encode("ascii"), pack("<II", 8 * line, total), 14841929))

    def test_invalid_dimensions(self):
        for i, value in ((0, 64.0), (0, True), (0, 8192), (1, "unknown"), (2, None)):
            args = list(pockets.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                pockets.fixture(*args)

    def test_registration_and_pairing(self):
        plan = pockets.STUDY.plan()
        rows = {pockets.label(*args): args for args in pockets.SAMPLES}
        self.assertEqual(len(rows), 24)
        self.assertEqual(set(plan["samples"]), set(rows))
        self.assertEqual(plan["comparisons"], pockets.comparisons())
        axes = dict(layouts=(1, 12, 1), latches=(2, 12, 1), sizes=(0, 20, 1), extremes=(0, 4, 5))
        self.assertEqual(plan["comparisons"].keys(), axes.keys())
        for key, pairs in plan["comparisons"].items():
            coordinate, count, step = axes[key]
            axis = (pockets.ACTIVE, pockets.LAYOUTS, pockets.LATCHES)[coordinate]
            self.assertEqual(len(pairs), count)
            self.assertEqual(len({frozenset(pair) for pair in pairs}), count)
            for left, right in pairs:
                a, b = rows[left], rows[right]
                self.assertEqual([i for i in range(3) if a[i] != b[i]], [coordinate])
                self.assertEqual(axis.index(b[coordinate]) - axis.index(a[coordinate]), step)
                x, y = (plan["samples"][k] for k in (left, right))
                self.assertNotEqual(x["stdin"], y["stdin"])
                self.assertEqual(x["stdout"] == y["stdout"], coordinate == 2)
                self.assertEqual((x["instructions"], y["instructions"]), (14841929, 14841929))

    def test_schedule(self):
        study = pockets.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.RESIDENT))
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
        cls.plan, cls.cases = pockets.STUDY.prepare(root)
        cls.binary = root / "pockets"

    def test_exact_output(self):
        self.assertEqual(self.plan, pockets.STUDY.plan())
        for args in pockets.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["pockets/" + pockets.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (pockets.fixture(*args)[1], b""))

    def test_invalid_controls(self):
        for raw in (b"", b"00", b"000\n", b"600", b"020", b"002", b"00/", b"\xff00", b"0\xff0", b"00\xff"):
            result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_only_limit_operand_changes(self):
        # Identical output cannot identify an incorrect latch dispatch.
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        blocks = {}
        addresses = {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
        for key, n in dict(_start=24, generate=28, finish=12).items():
            self.assertEqual(len(blocks[key]), n)
        self.assertEqual(blocks["generate"][-2], ("cmp", "$0x40000,%r11d"))
        self.assertTrue(blocks["generate"][-1][1].endswith("<generate>"))
        self.assertEqual(blocks["begin"][5], ("mov", "$0x105a4d,%ebp"))
        self.assertEqual(blocks["begin"][8], ("jmp", "*(%rax,%r9,8)"))
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        self.assertEqual(rodata.read_bytes(), pack("<2Q6I", addresses["register_latch"], addresses["stack_latch"],
                                                   64, 256, 1024, 4096, 16384, 262144))
        for name, limit in (("register_latch", "%ebp"), ("stack_latch", "(%rsp)")):
            self.assertEqual(addresses[name] % 128, 0)
            ops = blocks[name]
            self.assertEqual(ops[0], ("cmp", "$0x200000,%edi"))
            self.assertEqual(ops[2:6], [("add", "0x4(%rsi,%rdi,8),%ebx"), ("mov", "(%rsi,%rdi,8),%edi"),
                                        ("inc", "%edx"), ("cmp", limit + ",%edx")])
            for i, op, dest in ((1, "jae", "invalid"), (6, "jne", name), (7, "jmp", "finish")):
                self.assertEqual(ops[i][0], op)
                self.assertTrue(ops[i][1].endswith(f"<{dest}>"))
