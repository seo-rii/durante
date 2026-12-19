"""Verify the matched logical keys, physical spacing and instruction-count oracle."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import unpack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import page_marks as marks, walk_measure as trial
from collect import Invalid


class PageMarks(TestCase):
    def test_full_histograms_and_pages(self):
        for i, n in enumerate((32768, 131072)):
            state = 0xa2c79f65
            counts = Counter()
            for _ in range(n):
                state ^= state * 8192 % 2**32
                state ^= state // 131072
                state ^= state * 32 % 2**32
                counts[state // 2**21] += 1
            self.assertEqual(len(counts), 2048)
            self.assertEqual((min(counts.values()), max(counts.values())), ((4, 29), (39, 91))[i])
            expected = tuple(counts[k] for k in range(2048))
            for j, layout in enumerate(("dense", "sparse")):
                offsets = [key * (4100 if j else 4) for key in counts]
                self.assertEqual(len({x // 4096 for x in offsets}), 2048 if j else 2)
                self.assertLess(max(offsets), 2048 * 4100)
                self.assertEqual(Counter(x % 4096 for x in offsets), dict.fromkeys(range(0, 4096, 4), 2))
                for k, init in enumerate(("fresh", "cleared")):
                    for m, form in enumerate(("split", "memory")):
                        raw, out, instructions = marks.fixture(n, layout, init, form)
                        self.assertEqual(raw, f"{i}{j}{k}{m}".encode("ascii"))
                        self.assertEqual(unpack("<2048I", out), expected)
                        self.assertEqual(instructions, 14370 + (17 - 2 * m) * n + 918403 * k)

    def test_control_comparisons(self):
        plan = marks.STUDY.plan()
        cases = {marks.label(*args): args for args in marks.SAMPLES}
        self.assertEqual(len(cases), 16)
        self.assertEqual(plan["samples"].keys(), cases.keys())
        self.assertEqual(plan["comparisons"], marks.comparisons())
        for i, name in enumerate(("sizes", "layouts", "initialization", "forms")):
            pairs = plan["comparisons"][name]
            self.assertCountEqual([case for pair in pairs for case in pair], list(cases))
            for left, right in pairs:
                a, b = (marks.fixture(*cases[key]) for key in (left, right))
                self.assertEqual((a[0][i:i+1], b[0][i:i+1]), (b"0", b"1"))
                self.assertEqual([p for p in range(4) if a[0][p] != b[0][p]], [i])
                self.assertEqual(a[1] == b[1], name != "sizes")
                self.assertEqual(a[2] == b[2], name == "layouts")

    def test_registration_errors(self):
        for i, v in enumerate((32768.0, "wide", "warm", "direct")):
            params = list(marks.SAMPLES[0])
            params[i] = v
            with self.assertRaises(Invalid):
                marks.fixture(*params)

    def test_launches(self):
        study = marks.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients["base"], trial.WRITEBACK)
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:128], second[:128][::-1])
        for schedule in first, second:
            self.assertEqual(len(schedule), 192)
            for kind, count in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, arm in schedule if arm == kind), dict.fromkeys(study.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = marks.STUDY.prepare(root)
        cls.binary = root / marks.SOURCE.stem

    def test_all_outputs(self):
        self.assertEqual(self.plan, marks.STUDY.plan())
        for args in marks.SAMPLES:
            case = self.cases["page_marks/" + marks.label(*args)]
            p = subprocess.run([self.binary], input=case.stdin, capture_output=True, timeout=10, check=True)
            self.assertEqual((p.stdout, p.stderr), (marks.fixture(*args)[1], b""))

    def test_bad_input(self):
        for raw in (b"", b"000", b"0000\n", b"2000", b"0200", b"0020", b"0002", b"\x00111", b"111\xff"):
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("nm"), "requires objdump and nm")
    def test_matched_loops(self):
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        addresses = {name: int(a, 16) for a, name in re.findall(r"(?m)^([0-9a-f]+) \w (\w+)$", symbols)}
        self.assertEqual(addresses["table"] % 4096, 0)
        self.assertEqual(addresses["table_end"] - addresses["table"], 2048 * 4100)
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        sections = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {name: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", body)
                  for name, body in zip(sections[1::2], sections[2::2], strict=True)}
        self.assertEqual(blocks["_start"][12][0], "je")
        self.assertTrue(blocks["_start"][12][1].endswith("<dispatch>"))
        self.assertEqual(len(blocks["_start"]), 16)
        self.assertEqual([op for op, _ in blocks["clear"]], ["movdqa"] * 4 + ["add", "cmp", "jne"])
        self.assertEqual(blocks["clear"][4][1], "$0x40,%rdi")
        self.assertEqual(blocks["dispatch"][7], ("jmp", "*%rsi"))
        split, memory = blocks["loop_split"], blocks["loop_memory"]
        self.assertEqual(split[:12], memory[:12])
        self.assertEqual(split[12:15], [("mov", "(%r8,%r10,4),%edi"), ("sub", "$0x1,%edi"),
                                       ("mov", "%edi,(%r8,%r10,4)")])
        self.assertEqual(memory[12], ("subl", "$0x1,(%r8,%r10,4)"))
        for name, n in (("loop_split", 17), ("loop_memory", 15)):
            self.assertEqual(addresses[name] % 64, 0)
            self.assertEqual(blocks[name][n-2], ("sub", "$0x1,%edx"))
            self.assertTrue(blocks[name][n-1][1].endswith("<" + name + ">"))
            self.assertTrue(blocks[name][n][1].endswith("<finish>"))
        self.assertEqual([len(blocks[k]) for k in ("finish", "readback", "emit")], [3, 7, 9])
