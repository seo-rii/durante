"""Verify integer state, matched work, dispatch and loop layout."""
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

from . import device_metrics as metrics, int_units as units, walk_measure as trial
from collect import Invalid


def reference(x, op, count):
    """Apply an affine transform by squaring, or rotate the 64-character bit string."""
    if op == "rol":
        bits = f"{x:064b}"
        for _ in range(count % 64):
            bits = bits[7:] + bits[:7]
        return int(bits, 2)
    a, b = (1, 19) if op == "add" else (5, 0)
    mask = (1 << 64) - 1
    while count:
        if count & 1:
            x = (a * x + b) & mask
        a, b = a * a & mask, (a * b + b) & mask
        count >>= 1
    return x


class IntegerUnits(TestCase):
    def test_registered_dependencies_and_unpriced_rotations(self):
        panel = units.STUDY.registered_score()
        self.assertEqual(panel["launches"], 48 * 24)
        for arm in panel["arms"].values():
            readings = arm["timings"]
            self.assertEqual(arm["repeat"]["worst"], 1)
            self.assertEqual(arm["absolute"]["within"]["130"], 25)
            for key, clear, ordered in (("dependencies", 22, 22), ("multipliers", 12, 12),
                                        ("rotations", 3, 0), ("unrolls", 0, 0), ("sizes", 32, 32)):
                with self.subTest(axis=key):
                    pairs = [metrics.contrast(readings[a], readings[b]) for a, b in arm[key]["pairs"]]
                    result = metrics.first_runs(pairs, choices=True)["agreed_125"]
                    self.assertEqual((result["n"], result["durante"]["both"]), (clear, ordered))
            # Equal lengths and equal register layouts hid the throughput difference.
            for left, right in arm["rotations"]["pairs"]:
                self.assertEqual([x["estimates"] for x in readings[left]],
                                 [x["estimates"] for x in readings[right]])

    def test_dispatch_work_and_registers(self):
        requests = [bytes(v) for v in product(b"012", b"0123", b"01", b"01")]
        for i, args in enumerate(units.SAMPLES):
            with self.subTest(args=args):
                raw, output, count = units.fixture(*args)
                self.assertEqual(raw, requests[i])
                bits = int.from_bytes(raw, "little") ^ 0x30303030
                self.assertEqual(((bits * 0x040201) & 0xffffffff) >> 24, i % 16)
                n, op, u, dependency = args
                self.assertEqual(n % (4 * u), 0)
                self.assertEqual(count, 39 + n // (4 * u) * (4 * u + 3))
                steps = [n, 0, 0, 0] if dependency == "serial" else [n // 4] * 4
                values = [reference(x, op, t) for x, t in zip(units.SEEDS, steps, strict=True)]
                self.assertEqual(output, pack("<5Q", *values, n))

    def test_reject_unknown_fields(self):
        for field, value in ((0, 0), (0, float(units.UPDATES[0])), (1, "mul"), (2, True), (2, 2), (3, "two")):
            args = list(units.SAMPLES[0])
            args[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(Invalid):
                units.fixture(*args)

    def test_registered_pairs(self):
        plan = units.STUDY.plan()
        items = {units.label(*args): args for args in units.SAMPLES}
        self.assertEqual(plan["comparisons"], units.comparisons())
        self.assertEqual(set(plan["samples"]), set(items))
        axes = dict(dependencies=(3, 24), unrolls=(2, 24), multipliers=(1, 12), rotations=(1, 12), sizes=(0, 32))
        self.assertEqual(set(plan["comparisons"]), set(axes))
        for key, (i, n) in axes.items():
            pairs = plan["comparisons"][key]
            self.assertEqual(len(pairs), n)
            self.assertEqual(len({frozenset(pair) for pair in pairs}), n)
            for a, b in pairs:
                left, right = items[a], items[b]
                self.assertEqual([k for k in range(4) if left[k] != right[k]], [i])
                x, y = (plan["samples"][name] for name in (a, b))
                self.assertEqual(x["instructions"] == y["instructions"], key not in ("unrolls", "sizes"))
                self.assertEqual(x["stdout"] == y["stdout"], key in ("multipliers", "unrolls"))

    def test_schedule(self):
        study = units.STUDY
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.FEEDBACK))
        self.assertTrue(study.isolated_timer)
        a, b = [study.schedule(cpu) for cpu in trial.CPUS]
        self.assertEqual(a[:384], b[:384][::-1])
        for order in (a, b):
            self.assertEqual(len(order), 576)
            for arm, n in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(case for case, label in order if label == arm),
                                 dict.fromkeys(study.labels(), n))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.plan, cls.cases = units.STUDY.prepare(Path(tmp.name))
        cls.binary = next(iter(cls.cases.values())).binary

    def test_all_cases(self):
        self.assertEqual(self.plan, units.STUDY.plan())
        for args in units.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["int_units/" + units.label(*args)]
                p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (units.fixture(*args)[1], b""))

    def test_bad_input(self):
        for raw in (b"", b"000", b"0000\n", b"3000", b"0400", b"0020", b"0002", b"\xff000"):
            with self.subTest(raw=raw):
                p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump"), "requires objdump")
    def test_loop_layout(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*([0-9a-f]+):\s+(\w+)[ \t]*(.*)$", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        self.assertEqual([op for _, op, _ in blocks["_start"]].index("jmp") + 1, 23)
        self.assertEqual(len(blocks["finish"]), 15)
        loops = [v for k, v in blocks.items() if k.startswith("loop")]
        cases = product(units.OPERATIONS, units.UNROLLS, units.DEPENDENCIES)
        for (op, u, d), block in zip(cases, loops, strict=True):
            n = 4 * u
            offsets = [int(addr, 16) % 64 for addr, _, _ in block[:n + 4]]
            self.assertEqual(offsets, list(range(0, 4 * n, 4)) + [4 * n + k for k in (0, 3, 5, 7)])
            self.assertEqual([opc for _, opc, _ in block[:n + 4]], [op] * n + ["add", "cmp", "jb", "jmp"])
            destinations = [args.split(",")[-1] for _, _, args in block[:n]]
            registers = ["%r8", "%r9", "%r10", "%r11"] if d == "four" else ["%r8"] * 4
            self.assertEqual(destinations, registers * u)
