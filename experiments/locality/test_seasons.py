"""Check the changing subset independently of the closed-form traversal oracle."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import seasons, walk_measure as trial
from collect import Invalid


class Seasons(TestCase):
    def test_physical_cycles_and_answers(self):
        n = 262144
        physical = [None] * n
        for line in range(n):
            physical[line * 48265 % n] = line
        self.assertNotIn(None, physical)
        answers = {}
        for size in (512, 2048, 8192, 32768, 65536, 131072, n):
            # Build actual links from physical positions, then read every
            # payload including all the complete turns of each walk.
            links = {}
            for i in range(size):
                successor = (1664525 * i + 1013904223) & (size - 1)
                links[physical[i]] = (physical[successor], i + 1)
            self.assertGreater(max(links), n * 99 // 100)
            seen = set()
            position = total = 0
            for step in range(543037):
                if step < size:
                    seen.add(position)
                if step == size:
                    self.assertEqual((len(seen), position), (size, 0))
                position, payload = links[position]
                total += payload
            answers[size] = pack("<II", 8 * position + int(size == n), total & 0xffffffff)
        for i, (active, first, second) in enumerate(seasons.SAMPLES):
            raw, out, count = seasons.fixture(active, first, second)
            self.assertEqual(raw, bytes((i // 4, i // 2 % 2, i % 2)))
            self.assertEqual(out, b"".join(answers[n if slot else active] for slot in raw[1:]))
            self.assertEqual(count, 9325076)

    def test_pair_changes(self):
        rows = {seasons.label(*args): args for args in seasons.SAMPLES}
        self.assertEqual(len(rows), 24)
        axes = dict(openings=(12, [1]), endings=(12, [2]), orders=(6, [1, 2]), sizes=(20, [0]))
        pairs = seasons.comparisons()
        self.assertEqual(pairs.keys(), axes.keys())
        for name, (count, changed) in axes.items():
            self.assertEqual(len(pairs[name]), count)
            self.assertEqual(len({frozenset(pair) for pair in pairs[name]}), count)
            for left, right in pairs[name]:
                a, b = rows[left], rows[right]
                self.assertEqual([i for i in range(3) if a[i] != b[i]], changed)
                first, second = (seasons.fixture(*args)[1] for args in (a, b))
                if name == "orders":
                    self.assertEqual(first, second[8:] + second[:8])
                    self.assertNotEqual(first, second)
                elif name == "sizes":
                    self.assertEqual(seasons.ACTIVE.index(b[0]), seasons.ACTIVE.index(a[0]) + 1)
                    self.assertEqual(first == second, a[1:] == ("full", "full"))
                else:
                    self.assertEqual(first[:8] == second[:8], name == "endings")
                    self.assertEqual(first[8:] == second[8:], name == "openings")

    def test_bad_dimensions(self):
        for args in ((512.0, "full", "full"), (4096, "subset", "full"), (512, "", "full"), (512, "subset", 0)):
            with self.assertRaises(Invalid):
                seasons.fixture(*args)

    def test_measured_phase_change_in_both_orders(self):
        result = seasons.STUDY.registered_score()
        timings = result["arms"]["plus"]["timings"]
        self.assertEqual(len(timings), 24)
        for cpu in range(2):
            for size in (512, 2048):
                def times(first, second):
                    return timings[f"seasons/{size}/{first}/{second}"][cpu]["estimates"]
                hot, cold = times("subset", "subset"), times("full", "full")
                for mixed in (times("subset", "full"), times("full", "subset")):
                    self.assertLess(max(hot), min(mixed))
                    self.assertLess(max(mixed), min(cold))

    def test_schedule(self):
        study = seasons.STUDY
        self.assertTrue(study.isolated_timer)
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:192], second[:192][::-1])
        for schedule in (first, second):
            self.assertEqual(len(schedule), 288)
            for arm, repeats in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, a in schedule if a == arm), dict.fromkeys(study.labels(), repeats))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = seasons.STUDY.prepare(root)
        cls.elf = root / "seasons"

    def test_registered_inputs(self):
        self.assertEqual(self.plan, seasons.STUDY.plan())
        self.assertEqual(self.plan["comparisons"], seasons.comparisons())

    def test_both_outputs(self):
        self.assertEqual({case.binary for case in self.cases.values()}, {self.elf})
        for args in seasons.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["seasons/" + seasons.label(*args)]
                run = subprocess.run([self.elf], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((run.stdout, run.stderr), (seasons.fixture(*args)[1], b""))

    def test_reject_malformed_requests(self):
        for data in (b"", bytes(2), bytes(4), bytes((6, 0, 1)), bytes((1, 2, 1)), bytes((3, 0, 2))):
            run = subprocess.run([self.elf], input=data, capture_output=True, timeout=5)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (1, b"", b""))

    @skipUnless(which("objdump"), "requires objdump")
    def test_one_inner_loop_and_total_work(self):
        disassembly = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.elf], text=True)
        chunks = re.split(r"(?m)^[\da-f]+ <(\w+)>:\n", disassembly)
        blocks = {key: re.findall(r"(?m)^\s*[\da-f]+:\s+(\w+)[ \t]*(.*)$", text)
                  for key, text in zip(chunks[1::2], chunks[2::2], strict=True)}
        for name, i, target in (("fill", -2, "fill"), ("visit", -1, "visit"), ("save", -1, "phase")):
            self.assertTrue(blocks[name][i][1].endswith(f"<{target}>"))
        self.assertEqual(blocks["fill"][-3], ("cmp", "$0x1000000,%edi"))
        self.assertEqual(blocks["phase"][1], ("mov", "$0x8493d,%ecx"))
        self.assertEqual(blocks["visit"][:-1], [("add", "0x4(%rsi,%rdi,8),%ebx"),
                                               ("mov", "(%rsi,%rdi,8),%edi"), ("dec", "%ecx")])
        self.assertEqual(blocks["save"][-2], ("cmp", "$0x2,%r11d"))
        one = len(blocks["phase"]) + 543037 * len(blocks["visit"]) + len(blocks["save"])
        setup = len(blocks["_start"]) + 262144 * (len(blocks["fill"]) - 1) + 1
        self.assertEqual({case.instructions for case in self.cases.values()}, {setup + 2 * one + len(blocks["finish"])})
