"""Verify a fixed target set, independent outcomes and matching hot loops."""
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

from . import gather, walk_measure as trial
from collect import Invalid


def simulate(stride, shuffled):
    """Build the guest's sparse table explicitly, then read all keys in scan order."""
    state = 0xc001d00d
    keys, table = [], {}
    for i in range(32768):
        cell = (0x4453 * i) & 32767
        cell = ((cell ^ (cell // 128)) * 0x345b) & 32767
        if not shuffled:
            cell = i
        offset = ((cell * 0x9e3779b9) & 0xffffffff) // 65536
        index = cell * stride + (offset & (stride - 1))
        state ^= (state * 8192) % 2**32
        state ^= state // 131072
        state ^= (state * 32) % 2**32
        keys.append(index)
        table[index] = state
    return keys, [table[k] for k in keys]


class Gather(TestCase):
    def test_key_permutation_and_independent_outcomes(self):
        for x, (extent, stride) in enumerate(((128, 1), (2048, 16), (16384, 128))):
            for y, order in enumerate(("ordered", "shuffled")):
                keys, values = simulate(stride, y)
                self.assertEqual({k // stride for k in keys}, set(range(32768)))
                self.assertEqual(len({k // 1024 for k in keys}), extent // 4)
                self.assertEqual(len({k // 16 for k in keys}), min(extent * 16, 32768))
                if not y:
                    reference = keys
                    self.assertEqual(keys, sorted(keys))
                else:
                    self.assertEqual(sorted(keys), reference)
                    self.assertGreater(sum(a > b for a, b in zip(keys, keys[1:])), 12000)
                if not x and not y:
                    sequence = values
                self.assertEqual(values, sequence)
                fingerprint = sum(i * k for i, k in enumerate(keys))
                for z, outcome in enumerate(("constant", "mixed")):
                    threshold = (0xffffffff, 0x7fffffff)[z]
                    low, high = [], []
                    for k, word in zip(keys, values, strict=True):
                        (high if word > threshold else low).append(k)
                    self.assertEqual(len(high), 16319 if z else 0)
                    for j, (scans, instructions) in enumerate(((16, 7602289), (64, 21758257))):
                        raw, expected, count = gather.fixture(extent, scans, order, outcome)
                        self.assertEqual(raw, f"{x}{j}{y}{z}".encode("ascii"))
                        self.assertEqual(count, instructions)
                        self.assertEqual(expected, pack("<QQQII", fingerprint, sum(low) * scans,
                                                        sum(high) * scans, len(low) * scans, len(high) * scans))

    def test_invalid_dimensions(self):
        for i, value in ((0, 32), (0, 128.0), (1, 16.0), (1, 0), (2, "reverse"), (3, "rare")):
            args = list(gather.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                gather.fixture(*args)

    def test_registered_contrasts_and_schedule(self):
        study = gather.STUDY
        plan = study.plan()
        samples = {gather.label(*args): args for args in product(*gather.AXES)}
        self.assertEqual(len(samples), 24)
        self.assertEqual(set(plan["samples"]), set(samples))
        self.assertEqual(plan["comparisons"], gather.comparisons())
        axes = dict(extents=16, scans=12, orders=12, outcomes=12)
        self.assertEqual({k: len(v) for k, v in plan["comparisons"].items()}, axes)
        for i, axis in enumerate(axes):
            pairs = plan["comparisons"][axis]
            self.assertEqual(len({frozenset(pair) for pair in pairs}), axes[axis])
            for a, b in pairs:
                left, right = samples[a], samples[b]
                self.assertEqual([j for j in range(4) if left[j] != right[j]], [i])
                values = gather.AXES[i]
                self.assertEqual(values.index(right[i]), values.index(left[i]) + 1)
                x, y = plan["samples"][a], plan["samples"][b]
                self.assertNotEqual(x["stdin"], y["stdin"])
                self.assertNotEqual(x["stdout"], y["stdout"])
                self.assertEqual(x["instructions"] == y["instructions"], axis != "scans")
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.FOOTPRINT))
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
        cls.plan, cls.cases = gather.STUDY.prepare(root)
        cls.binary = root / "gather"

    def test_exact_output(self):
        self.assertEqual(self.plan, gather.STUDY.plan())
        for args in gather.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["gather/" + gather.label(*args)]
                p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (gather.fixture(*args)[1], b""))

    def test_invalid_controls(self):
        for raw in (b"", b"000", b"0000\n", b"3000", b"4000", b"0200", b"0020", b"0002", b"000\xff"):
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("nm"), "requires objdump and nm")
    def test_fixed_instruction_counts_and_lookup_shape(self):
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        addresses = {name: int(a, 16) for a, name in re.findall(r"(?m)^([0-9a-f]+) \w (\w+)$", symbols)}
        self.assertEqual(addresses["table"] % 4096, 0)
        self.assertEqual(addresses["keys"] - addresses["table"], 16 << 20)
        self.assertEqual(addresses["key_end"] - addresses["keys"], 4 * gather.KEYS)
        self.assertEqual(addresses["lookup"] % 64, 0)
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        for name, length in dict(_start=27, fill=7, initialize=3, generate=32, begin=4, finish=15).items():
            self.assertEqual(len(blocks[name]), length, name)
        for name in ("fill", "generate"):
            self.assertTrue(blocks[name][-1][1].endswith("<" + name + ">"))
        self.assertEqual([op for op, _ in blocks["scan"]][:2], ["lea", "jmp"])
        self.assertTrue(blocks["scan"][1][1].endswith("<lookup>"))
        self.assertEqual(blocks["lookup"][:2], [("mov", "(%rdi),%eax"), ("cmp", "(%rsi,%rax,4),%ecx")])
        self.assertEqual([op for op, _ in blocks["lookup"]], ["mov", "cmp", "jb"])
        self.assertTrue(blocks["lookup"][-1][1].endswith("<above>"))
        for name in ("below", "above"):
            self.assertEqual([op for op, _ in blocks[name]][:3], ["add", "inc", "jmp"])
            self.assertTrue(blocks[name][2][1].endswith("<advance>"))
        self.assertEqual([op for op, _ in blocks["advance"]], ["add", "cmp", "jne", "dec", "jne"])
        self.assertTrue(blocks["advance"][2][1].endswith("<lookup>"))
        self.assertTrue(blocks["advance"][4][1].endswith("<scan>"))
