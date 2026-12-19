"""Check first-touch addresses, memory effects and executed loop instructions."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import touches, walk_measure as trial
from collect import Invalid


def simulate(n, mask):
    state = 0xcab00d1e
    counts = {}
    total = old = 0
    for _ in range(n):
        state = (state * 0x19660d + 0x3c6ef35f) & 0xffffffff
        word = (state >> 8) & mask
        total += word
        value = counts.get(word, 0)
        old += value
        counts[word] = value + 1
    return state, counts[word], total, old, len({i >> 10 for i in counts})


class Touches(TestCase):
    def test_address_masks_and_collision_sums(self):
        for i, n in enumerate((65536, 262144)):
            for j, kib in enumerate((256, 8192, 65536)):
                for k, area in enumerate(("hot", "spread")):
                    mask = ((kib << 8) - 1) >> (4 if k == 0 else 0)
                    state, last, total, old, pages = simulate(n, mask)
                    expected = 16091 if (i, j, k) == (0, 2, 1) else (mask + 1) // 1024
                    self.assertEqual(pages, expected)
                    for m, mode in enumerate(("read", "write")):
                        raw, stdout, count = touches.fixture(n, kib, area, mode)
                        self.assertEqual(raw, f"{i}{j}{k}{m}".encode("ascii"))
                        self.assertEqual(count, 45 + 12 * n)
                        self.assertEqual(stdout, pack("<IIQQ", state, last * m, total, old * m))

    def test_invalid_fields(self):
        for i, value in ((0, 0), (0, 65536.0), (1, 256.0), (1, 65537), (2, "read"), (3, "spread")):
            args = list(touches.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                touches.fixture(*args)

    def test_registration_and_pairs(self):
        plan = touches.STUDY.plan()
        items = {touches.label(*args): args for args in touches.SAMPLES}
        self.assertEqual(set(plan["samples"]), set(items))
        self.assertEqual(plan["comparisons"], touches.comparisons())
        axes = {"sizes": 12, "footprints": 16, "spreads": 12, "writes": 12}
        self.assertEqual({k: len(v) for k, v in plan["comparisons"].items()}, axes)
        for i, key in enumerate(axes):
            pairs = plan["comparisons"][key]
            self.assertEqual(len({frozenset(row) for row in pairs}), axes[key])
            for left, right in pairs:
                a, b = items[left], items[right]
                self.assertEqual([j for j in range(4) if a[j] != b[j]], [i])
                axis = touches.AXES[i]
                self.assertEqual(axis.index(b[i]), axis.index(a[i]) + 1)
                x, y = (plan["samples"][k] for k in (left, right))
                self.assertEqual(x["instructions"] == y["instructions"], key != "sizes")
                self.assertNotEqual(x["stdout"], y["stdout"])

    def test_schedule(self):
        study = touches.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.ROTATION))
        self.assertEqual(len(touches.SAMPLES), 24)
        a, b = [study.schedule(cpu) for cpu in trial.CPUS]
        self.assertEqual(a[:192], b[:192][::-1])
        for order in (a, b):
            self.assertEqual(len(order), 288)
            for arm, n in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), n))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = touches.STUDY.prepare(root)
        cls.binary = root / "touches"

    def test_registration_and_native_output(self):
        self.assertEqual(self.plan, touches.STUDY.plan())
        for args in touches.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["touches/" + touches.label(*args)]
                p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (touches.fixture(*args)[1], b""))

    def test_malformed_input(self):
        for raw in (b"", b"000", b"0000\n", b"2000", b"0300", b"0020", b"0002", b"0\xff00"):
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("nm"), "requires objdump and nm")
    def test_matched_loops(self):
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        addresses = {name: int(addr, 16) for addr, name in re.findall(r"(?m)^([0-9a-f]+) \w (\w+)$", symbols)}
        self.assertEqual(addresses["table"] % 4096, 0)
        self.assertEqual(addresses["result"] - addresses["table"], 64 << 20)
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        self.assertEqual([op for op, _ in blocks["_start"]].index("jmp") + 1, 29)
        self.assertEqual(len(blocks["finish"]), 15)
        for mode, dest in (("read", "%r14d"), ("write", "(%r8,%r10,4)")):
            key = "loop_" + mode
            self.assertEqual(addresses[key] % 64, 0)
            loop = blocks[key][:13]
            self.assertEqual([op for op, _ in loop],
                             "imul add mov shr and add mov add add mov sub jne jmp".split())
            self.assertEqual(loop[6][1], "(%r8,%r10,4),%edi")
            self.assertEqual(loop[9][1], "%edi," + dest)
            self.assertTrue(loop[11][1].endswith("<" + key + ">"))
            self.assertTrue(loop[12][1].endswith("<finish>"))
        self.assertEqual(blocks["loop_read"][:9], blocks["loop_write"][:9])
