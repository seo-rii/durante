"""Validate the address multiset, live chains and exact work of each ring walk."""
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

from . import chases, walk_measure as trial
from collect import Invalid


def ring(n):
    """Build the forward sequence as line numbers, then connect every successor."""
    mask = n - 1
    order = []
    for i in range(n):
        x = i * 0x4453 & mask
        order.append((x ^ (x // 32)) * 0x345b & mask)
    links = [0] * n
    for a, b in zip(order, order[1:] + order[:1], strict=True):
        links[a] = b
    return links, [order[j * n // 8] for j in (0, 4, 2, 6, 1, 5, 3, 7)]


class Chases(TestCase):
    def test_one_cycle_per_group_of_lanes(self):
        counts = ((597583, 1777231), (651343, 1830991), (1081423, 2261071), (4522063, 5701711))
        for i, extent in enumerate((32, 256, 2048, 16384)):
            n = extent * 16
            links, seeds = ring(n)
            for k, width in enumerate((1, 2, 4, 8)):
                cursors = seeds.copy()
                seen = bytearray(n)
                total = 0
                for _ in range(n // width):
                    for lane in range(width):
                        old = cursors[lane]
                        seen[old] += 1
                        cursors[lane] = links[old]
                        total += 64 * cursors[lane]
                self.assertEqual(seen.count(1), n)
                self.assertCountEqual(cursors[:width], seeds[:width])
                for j, visits in enumerate((262144, 786432)):
                    raw, answer, count = chases.fixture(extent, visits, width, 8 // width)
                    self.assertEqual(raw, f"{i}{j}{k}".encode("ascii"))
                    self.assertEqual(visits % n, 0)
                    self.assertEqual(answer, pack("<QQ", total * (visits // n), 64 * sum(cursors)))
                    self.assertEqual(count, counts[i][j])

    def test_invalid_dimensions(self):
        for index, value in ((0, 16), (0, 32.0), (1, 0), (1, 262144.0), (2, 2), (2, True), (3, 4), (3, 8.0)):
            args = list(chases.SAMPLES[0])
            args[index] = value
            with self.assertRaises(Invalid):
                chases.fixture(*args)

    def test_registration(self):
        plan = chases.STUDY.plan()
        rows = {chases.label(k, n, *s): (k, n, s)
                for k, n, s in product(chases.EXTENTS_KIB, chases.VISITS, chases.SHAPES)}
        self.assertEqual(len(rows), 32)
        self.assertEqual(set(plan["samples"]), set(rows))
        self.assertEqual(plan["comparisons"], chases.comparisons())
        sizes = dict(extents=24, visits=16, lanes=24, serial=8)
        self.assertEqual({k: len(v) for k, v in plan["comparisons"].items()}, sizes)
        for name, size in sizes.items():
            pairs = plan["comparisons"][name]
            self.assertEqual(len({frozenset(pair) for pair in pairs}), size)
            index = dict(extents=0, visits=1, lanes=2, serial=2)[name]
            axis = (chases.EXTENTS_KIB, chases.VISITS, chases.SHAPES)[index]
            for left, right in pairs:
                a, b = rows[left], rows[right]
                self.assertEqual([i for i in range(3) if a[i] != b[i]], [index])
                self.assertEqual(axis.index(b[index]) - axis.index(a[index]), 3 if name == "serial" else 1)
                x, y = (plan["samples"][key] for key in (left, right))
                self.assertNotEqual(x["stdin"], y["stdin"])
                self.assertEqual(x["stdout"] == y["stdout"], index == 2)
                self.assertEqual(x["instructions"] == y["instructions"], index == 2)

    def test_schedule(self):
        study = chases.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.OVERLAP))
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:256], second[:256][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 384)
            for arm, n in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), n))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = chases.STUDY.prepare(root)
        cls.binary = root / "chases"

    def test_exact_output(self):
        self.assertEqual(self.plan, chases.STUDY.plan())
        for args in chases.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["chases/" + chases.label(*args)]
                p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (chases.fixture(*args)[1], b""))

    def test_invalid_controls(self):
        for raw in (b"", b"00", b"000\n", b"400", b"020", b"004", b"00/", b"\xff00", b"0\xff0", b"00\xff"):
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("nm") and which("objcopy"), "requires GNU binutils")
    def test_dispatch_and_live_registers(self):
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        addresses = {name: int(a, 16) for a, name in re.findall(r"(?m)^([0-9a-f]+) \w (\w+)$", symbols)}
        self.assertEqual(addresses["table"] % 4096, 0)
        self.assertEqual(addresses["seeds"] - addresses["table"], 16 << 20)
        # All widths return the same result. Check the dispatch table to
        # catch a guest that runs the same correct loop for every input.
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        targets = [addresses[f"walk{width}"] for width in (1, 2, 4, 8)]
        self.assertEqual(rodata.read_bytes(), pack("<4Q6I", *targets, 512, 4096, 32768, 262144, 32768, 98304))
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        for name, length in dict(_start=26, generate=13, seed=2, next=2, finish=22).items():
            self.assertEqual(len(blocks[name]), length, name)
        self.assertTrue(blocks["generate"][-1][1].endswith("<next>"))
        self.assertTrue(blocks["next"][-1][1].endswith("<generate>"))
        entry = blocks["begin"]
        for i, eighth in enumerate((0, 4, 2, 6, 1, 5, 3, 7)):
            self.assertIn(f",%r{i + 8}d", entry[i][1])
            self.assertIn(f"# {addresses['seeds'] + eighth * 4:x} ", entry[i][1])
        self.assertEqual(entry[10], ("mov", f"{addresses['walks']:#x}(,%rdx,8),%rbp"))
        self.assertEqual(entry[13], ("jmp", "*%rbp"))
        for width in (1, 2, 4, 8):
            key = f"walk{width}"
            self.assertEqual(addresses[key] % 128, 0)
            ops = blocks[key]
            for i, acc in enumerate(("rax", "rbx", "rdx", "rsi") * 2):
                reg = f"%r{8 + i % width}"
                self.assertEqual(ops[2 * i], ("mov", f"(%rdi,{reg},1),{reg}d"))
                self.assertEqual(ops[2 * i + 1], ("add", f"{reg},%{acc}"))
            self.assertEqual(ops[16], ("dec", "%ecx"))
            for i, (op, target) in enumerate((("jne", key), ("jmp", "finish")), 17):
                self.assertEqual(ops[i][0], op)
                self.assertTrue(ops[i][1].endswith(f"<{target}>"))
