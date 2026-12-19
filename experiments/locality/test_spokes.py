"""Verify the full pointer ring, dispatch, workload and unroll comparisons."""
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

from . import spokes, walk_measure as trial
from collect import Invalid


def ring(n):
    """Construct every successor in forward order by incrementing the permutation input."""
    links = [None] * n
    x = prev = 0
    for _ in range(n):
        x = (x + 0xb56d) & (n - 1)
        nxt = ((x ^ (x // 128)) * 0x594d) & (n - 1)
        links[prev] = nxt
        prev = nxt
    return links


class Spokes(TestCase):
    def test_cycle_and_three_endpoints(self):
        counts = ((1372268, 1110116, 979040, 913502),
                  (1802348, 1540196, 1409120, 1343582),
                  (5242988, 4980836, 4849760, 4784222))
        for i, extent in enumerate((256, 2048, 16384)):
            n = extent * 16
            links = ring(n)
            seeds = []
            seen = bytearray(n)
            p = 0
            for step in range(n):
                if step in (0, n // 3, 2 * (n // 3)):
                    seeds.append(p)
                seen[p] = 1
                p = links[p]
            self.assertEqual((p, sum(seen)), (0, n))
            for j, lanes in enumerate((1, 3)):
                cursor = seeds.copy()
                for lane in range(lanes):
                    p = cursor[lane]
                    for _ in range(786456 // lanes):
                        p = links[p]
                    self.assertNotEqual(cursor[lane], p)
                    cursor[lane] = p
                answer = pack("<3Q", *(64 * pos for pos in cursor))
                for k, (loads, rounds) in enumerate(spokes.SHAPES):
                    self.assertEqual(loads * rounds, 786456)
                    self.assertEqual(spokes.fixture(extent, lanes, loads, rounds),
                                     (f"{i}{j}{k}".encode("ascii"), answer, counts[i][k]))

    def test_invalid_dimensions(self):
        for index, value in ((0, 32), (0, 256.0), (1, True), (1, 2), (2, 1), (2, 3.0), (3, 131076), (3, 262152.0)):
            args = list(spokes.SAMPLES[0])
            args[index] = value
            with self.assertRaises(Invalid):
                spokes.fixture(*args)

    def test_registration_and_pairing(self):
        plan = spokes.STUDY.plan()
        axes = (spokes.EXTENTS_KIB, spokes.LANES, spokes.SHAPES)
        rows = {spokes.label(k, w, *s): (k, w, s) for k, w, s in product(*axes)}
        self.assertEqual(len(rows), 24)
        self.assertEqual(set(plan["samples"]), set(rows))
        self.assertEqual(plan["comparisons"], spokes.comparisons())
        sizes = dict(unroll=18, extremes=6, lanes=12, extents=16)
        self.assertEqual({k: len(v) for k, v in plan["comparisons"].items()}, sizes)
        for name, pairs in plan["comparisons"].items():
            self.assertEqual(len({frozenset(pair) for pair in pairs}), sizes[name])
            index = dict(unroll=2, extremes=2, lanes=1, extents=0)[name]
            axis = axes[index]
            for left, right in pairs:
                a, b = rows[left], rows[right]
                self.assertEqual([i for i in range(3) if a[i] != b[i]], [index])
                self.assertEqual(axis.index(b[index]) - axis.index(a[index]), 3 if name == "extremes" else 1)
                x, y = (plan["samples"][key] for key in (left, right))
                self.assertNotEqual(x["stdin"], y["stdin"])
                self.assertEqual(x["stdout"] == y["stdout"], index == 2)
                self.assertEqual(x["instructions"] == y["instructions"], index == 1)
                if index == 2:
                    self.assertEqual(x["instructions"] - y["instructions"], 2 * (a[2][1] - b[2][1]))

    def test_schedule(self):
        study = spokes.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.DEPTH))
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
        cls.plan, cls.cases = spokes.STUDY.prepare(root)
        cls.binary = root / "spokes"

    def test_exact_output(self):
        self.assertEqual(self.plan, spokes.STUDY.plan())
        for args in spokes.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["spokes/" + spokes.label(*args)]
                p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (spokes.fixture(*args)[1], b""))

    def test_invalid_controls(self):
        for raw in (b"", b"00", b"000\n", b"300", b"020", b"004", b"00/", b"\xff00", b"0\xff0", b"00\xff"):
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("nm") and which("objcopy"), "requires GNU binutils")
    def test_fully_wide_loads_and_unroll_dispatch(self):
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        addresses = {name: int(a, 16) for a, name in re.findall(r"(?m)^([0-9a-f]+) \w (\w+)$", symbols)}
        self.assertGreaterEqual(addresses["_start"], 1 << 32)
        self.assertGreater(addresses["table"], addresses["_start"])
        self.assertLess(addresses["table"] - addresses["_start"], 1 << 20)
        # Every unroll produces the same output. Verify the selected
        # trip counts and addresses in the executable as well.
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        loops = [(f"{name}{u}", w, u) for name, w in (("one", 1), ("three", 3)) for u in (3, 6, 12, 24)]
        targets = [addresses[key] for key, _, _ in loops]
        nodes = (4096, 32768, 262144)
        self.assertEqual(rodata.read_bytes(), pack("<8Q10I", *targets, 262152, 131076, 65538, 32769,
                                                   *nodes, *(n // 3 for n in nodes)))
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        for name, length in dict(_start=28, generate=15, finish=16).items():
            self.assertEqual(len(blocks[name]), length, name)
        entry = blocks["_start"]
        self.assertEqual(entry[19][0], "lea")
        self.assertTrue(entry[19][1].endswith("<walks>"))
        self.assertEqual(entry[20], ("mov", "0x40(%rbp,%rcx,4),%r12d"))
        self.assertEqual(entry[21], ("lea", "(%rcx,%rdx,4),%ecx"))
        self.assertEqual(entry[22], ("mov", "0x50(%rbp,%rax,4),%ebx"))
        self.assertEqual(entry[23], ("mov", "0x5c(%rbp,%rax,4),%edx"))
        self.assertEqual(entry[24], ("mov", "0x0(%rbp,%rcx,8),%rbp"))
        self.assertTrue(blocks["generate"][-1][1].endswith("<generate>"))
        self.assertEqual(blocks["begin"][22], ("jmp", "*%rbp"))
        for key, width, count in loops:
            self.assertEqual(addresses[key] % 128, 0)
            ops = blocks[key]
            for i in range(count):
                reg = f"%r{8 + i % width}"
                self.assertEqual(ops[i], ("mov", f"({reg}),{reg}"))
            self.assertEqual(ops[count], ("dec", "%r12d"))
            for i, (op, target) in enumerate((("jne", key), ("jmp", "finish")), count + 1):
                self.assertEqual(ops[i][0], op)
                self.assertTrue(ops[i][1].endswith(f"<{target}>"))
