"""Check copy dependencies, the clamp recurrence and executed instruction counts."""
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

from . import copies, walk_measure as trial
from collect import Invalid


class Copies(TestCase):
    def test_unsigned_clamp(self):
        # Execute the recurrence until the first return to the initial state.
        # Count visits to each position independently of the fixture's formula.
        for wide, bits in enumerate((32, 64)):
            mask = (1 << bits) - 1
            low, high = -309 & mask, -5 & mask
            x, values = low, []
            for _ in range(64):
                x = max(low, min(high, (x + 17) & mask))
                values.append(x)
                if x == low:
                    break
            self.assertEqual(values[-2:], [high, low])
            self.assertEqual(len(values), 19)
            n = 8388608
            visits = [(n - i - 1) // len(values) + 1 for i in range(len(values))]
            self.assertEqual(sum(visits), n)
            total = sum(x * count for x, count in zip(values, visits, strict=True))
            last = values[(n - 1) % len(values)]
            for long, work in enumerate(("short", "long")):
                sums = [long * n * (a + b) for a, b in ((3, 13), (5, 17), (7, 19), (11, 23))]
                for op, path in product(range(2), repeat=2):
                    raw, stdout, _ = copies.fixture(bits, work, ("mov", "lea")[op], ("direct", "copy")[path])
                    self.assertEqual(raw, bytes((wide, long, op, path)))
                    self.assertEqual(stdout, pack("<6Q", last, total & 0xffffffffffffffff, *sums))

    def test_invalid_dimensions(self):
        for i, invalid in enumerate((32.0, "medium", "add", "both")):
            args = list(copies.SAMPLES[0])
            args[i] = invalid
            with self.assertRaises(Invalid):
                copies.fixture(*args)

    def test_comparison_axes(self):
        samples = {copies.label(*args): args for args in copies.SAMPLES}
        self.assertEqual(len(samples), 16)
        groups = dict(mov=3, lea=3, direct=2, copy=2, widths=0, work=1)
        pairs = copies.comparisons()
        self.assertEqual(pairs.keys(), groups.keys())
        for name, axis in groups.items():
            self.assertEqual(len(pairs[name]), 4 if axis >= 2 else 8)
            self.assertEqual(len({tuple(p) for p in pairs[name]}), len(pairs[name]))
            for left, right in pairs[name]:
                a, b = samples[left], samples[right]
                self.assertEqual([i for i in range(4) if a[i] != b[i]], [axis])
                self.assertEqual((a[axis], b[axis]), (copies.WIDTHS, copies.WORK, copies.OPS, copies.PATHS)[axis])
                if axis >= 2:
                    self.assertIn(name, a)
                x, y = (copies.fixture(*args) for args in (a, b))
                self.assertNotEqual(x[0], y[0])
                self.assertEqual(x[1] == y[1], axis >= 2)
                self.assertEqual(y[2] - x[2], 8 * 8388608 if axis == 1 else 0)

    def test_schedule(self):
        study = copies.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.BRANCHES))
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
        cls.plan, cls.cases = copies.STUDY.prepare(root)
        cls.binary = root / "copies"

    def test_registration(self):
        self.assertEqual(self.plan, copies.STUDY.plan())

    def test_outputs(self):
        for args in copies.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["copies/" + copies.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (copies.fixture(*args)[1], b""))

    def test_reject_malformed_parameters(self):
        invalid = [bytes(n) for n in (0, 1, 2, 3, 5)]
        invalid.extend(bytes(i) + bytes([b]) + bytes(3 - i) for i, b in product(range(4), (2, 255)))
        for raw in invalid:
            with self.subTest(raw=raw):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_dependency_and_instruction_count(self):
        dump = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", dump)
        starts, blocks, ends = {}, {}, {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            starts[name] = int(addr, 16)
            blocks[name] = []
            for pc, op, args in re.findall(r"(?m)^\s*([0-9a-f]+):\s+(\w+)[ \t]*(.*)$", code):
                blocks[name].append((op, args))
                if op == "jmp":
                    ends[name] = int(pc, 16)
                    break  # Skip alignment padding.
        sections = {}
        for section in (".rodata", ".text"):
            path = self.binary.with_suffix(section)
            subprocess.run(["objcopy", "-j", section, "-O", "binary", self.binary, path], check=True)
            sections[section] = path.read_bytes()
        header = blocks["_start"]
        self.assertEqual(header[7], ("mov", "(%rsi),%r15d"))
        self.assertEqual(header[10:12], [("imul", "$0x8040201,%r15d,%r15d"), ("shr", "$0x18,%r15d")])
        self.assertIn(("mov", "$0x800000,%ecx"), header)
        self.assertRegex(header[-1][1], r"^\*0x[0-9a-f]+\(,%r15,8\)$")
        targets, direct = [], {}
        for width, work, op, path in copies.SAMPLES:
            name = f"{work}{width}_{op}_{path}"
            targets.append(starts[name])
            self.assertEqual(starts[name] % 128, 0)
            reg = "%e" if width == 32 else "%r"
            selected, copied = reg + "dx", reg + "ax"
            upper, lower = reg + "di," + selected, reg + "si," + selected
            body = blocks[name][:-1]
            self.assertEqual(body[:7], [
                ("lea", ("0x11(%rdx)," if path == "direct" else "0x11(%rax),") + selected),
                ("cmp", upper), ("cmova", upper), ("cmp", lower), ("cmovb", lower),
                (op, (selected if op == "mov" else "(%rdx)") + "," + copied), ("add", "%rax,%rbx")])
            adds = (3, 5, 7, 11, 13, 17, 19, 23) if work == "long" else ()
            self.assertEqual(body[7:-2], [("add", f"$0x{x:x},%r{8 + i % 4}") for i, x in enumerate(adds)])
            self.assertEqual(body[-2:], [("dec", "%ecx"), ("jne", f"{starts[name]:x} <{name}>")])
            self.assertEqual(blocks[name][-1], ("jmp", f"{starts['finish']:x} <finish>"))
            actual = len(header) + len(body) * 8388608 + 1 + len(blocks["finish"])
            self.assertEqual(copies.fixture(width, work, op, path)[2], actual)

            # The only changed byte in a pair is the first LEA's ModR/M byte.
            offset = starts["_start"]
            data = sections[".text"][starts[name] - offset:ends[name] - offset]
            self.assertLessEqual(len(data), 64)
            if path == "direct":
                direct[width, work, op] = data
            else:
                diff = [i for i, (a, b) in enumerate(zip(direct[width, work, op], data, strict=True)) if a != b]
                self.assertEqual(diff, [1 if width == 32 else 2])
        self.assertEqual(sections[".rodata"], pack("<16Q", *targets))
