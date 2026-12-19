"""Check complete transfers, direction symmetry and the fixed instruction path."""
from collections import Counter
from itertools import product
from pathlib import Path
import platform
import re
from shutil import which
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase, skipUnless

from . import buffer_ops as ops, walk_measure as trial
from collect import Invalid


class BufferOperations(TestCase):
    def test_registered_payload_and_calls(self):
        plan = ops.STUDY.plan()
        self.assertEqual(len(plan["samples"]), 12)
        for pages, direction, size in product((1, 4, 12), ("read", "write"), (1, 256)):
            n = pages * 4096
            name = f"{n}/{direction}/{size}"
            raw, out, instructions = ops.fixture(n, direction, size)
            with self.subTest(name=name):
                header = f"{(1, 4, 12).index(pages)}{int(direction == 'write')}{int(size == 256)}\n".encode()
                data = bytes(a ^ b for a in range(16 * pages) for b in range(256))
                self.assertEqual(raw, header + bytes(4092) + data)
                self.assertEqual(out, data)
                self.assertLess(len(out), ops.benchmark.overhead.MAX_CAPTURE)
                reads = 1 + (pages if direction == "write" else n // size)
                writes = pages if direction == "read" else n // size
                self.assertEqual(instructions, 29 + 7 * (reads - 1 + writes))
                self.assertEqual(plan["samples"][name], dict(
                    size=n + 4096, stdin=ops.benchmark.sha(raw), stdout=ops.benchmark.sha(out),
                    reads=reads, writes=writes, instructions=instructions))
        for params in ((1024, "read", 1), (4096, "read", True), (4096, "read", 2), (4096, "other", 256)):
            with self.assertRaises(Invalid):
                ops.fixture(*params)

    def test_pairs_and_schedule(self):
        plan = ops.STUDY.plan()
        axes = dict(chunks=(2, 6), directions=(1, 6), sizes=(0, 8))
        self.assertEqual(plan["comparisons"], ops.comparisons())
        self.assertEqual(plan["comparisons"].keys(), axes.keys())
        for name, pairs in plan["comparisons"].items():
            index, count = axes[name]
            self.assertEqual(len(pairs), count)
            self.assertEqual(len({frozenset(pair) for pair in pairs}), count)
            for a, b in pairs:
                left, right = a.split("/"), b.split("/")
                self.assertEqual([i for i in range(3) if left[i] != right[i]], [index])
                x, y = (plan["samples"][k] for k in (a, b))
                self.assertEqual(x["instructions"] == y["instructions"], name == "directions")
                self.assertEqual(x["stdout"] == y["stdout"], name != "sizes")
        self.assertEqual(ops.STUDY.clients, dict(base=trial.CONTROL, plus=trial.ROTATION))
        self.assertTrue(ops.STUDY.isolated_timer)
        first, second = [ops.STUDY.schedule(cpu) for cpu in trial.CPUS]
        self.assertEqual(first[:96], second[:96][::-1])
        for schedule in (first, second):
            self.assertEqual(len(schedule), 144)
            for arm, count in (("native", 8), ("plus", 2), ("base", 2)):
                tally = Counter(k for k, a in schedule if a == arm)
                self.assertEqual(tally, dict.fromkeys(ops.STUDY.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.plan, cls.cases = ops.STUDY.prepare(Path(tmp.name))
        cls.binary = next(iter(cls.cases.values())).binary

    def test_echo_and_truncated_input(self):
        self.assertEqual(self.plan, ops.STUDY.plan())
        for name, case in self.cases.items():
            with self.subTest(name=name), TemporaryFile() as stream:
                stream.write(case.stdin)
                stream.seek(0)
                p = subprocess.run([case.binary], stdin=stream, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (case.stdin[4096:], b""))
        raw = ops.fixture(4096, "read", 256)[0]
        headers = (b"300\n", b"020\n", b"002\n", b"000 ", b"\xff00\n")
        for bad in (b"", raw[:4095], raw[:-1], *(header + raw[4:] for header in headers)):
            p = subprocess.run([self.binary], input=bad, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump"), "requires objdump")
    def test_instruction_path(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        self.assertEqual(len(blocks["_start"]), 23)
        self.assertEqual(blocks["_start"].count("syscall"), 1)
        self.assertEqual(blocks["rewind"], ["lea", "mov", "mov"])
        self.assertEqual(blocks["finish"], ["xor", "mov", "syscall"])
        for kind, first in (("read", "xor"), ("write", "mov")):
            self.assertEqual(blocks[kind + "_loop"], [first, "syscall", "cmp", "jne", "add", "cmp", "jb"])
