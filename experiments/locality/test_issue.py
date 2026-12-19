"""Check fixed feedback, independent integer work and loop encoding."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import issue, walk_measure as trial
from collect import Invalid


class Issue(TestCase):
    def test_endpoint_and_checksum(self):
        mask = (1 << 64) - 1
        for kind, chain in enumerate(("add", "imul")):
            def step(x):
                x += 3
                x = x * 5 if kind else x + 5
                x += 7
                x = x * 11 if kind else x + 11
                return x + 13

            # Compose the single step with itself 22 times, doubling the
            # number of iterations each time. No geometric division here.
            a, b = step(1) - step(0), step(0)
            for _ in range(22):
                a, b = (a * a) & mask, (a * b + b) & mask
            end = (a * -143 + b) & mask
            for index, n in enumerate((0, 4, 8, 12, 16, 24, 32)):
                lanes = [0] * 8
                for i in range(n):
                    lanes[i % 8] += (i + 1) * 4194304
                total = (end + 4194304 * n * (n + 1) // 2) & mask
                for mode, copy in enumerate(("mov", "lea")):
                    raw, output, _ = issue.fixture(n, chain, copy)
                    self.assertEqual(raw, bytes((index, kind, mode)))
                    self.assertEqual(output, pack("<10Q", end, *lanes, total))

    def test_invalid_dimensions(self):
        for i, invalid in ((0, False), (0, 8.0), (0, 20), (1, "mul"), (2, "direct")):
            args = list(issue.SAMPLES[0])
            args[i] = invalid
            with self.assertRaises(Invalid):
                issue.fixture(*args)

    def test_sweep(self):
        labels = {issue.label(*args): args for args in issue.SAMPLES}
        self.assertEqual(len(labels), 28)
        sizes = dict(add=12, imul=12, span=4, chains=14, copies=14)
        groups = issue.comparisons()
        self.assertEqual(groups.keys(), sizes.keys())
        for name, pairs in groups.items():
            self.assertEqual(len(pairs), sizes[name])
            self.assertEqual(len(set(map(tuple, pairs))), sizes[name])
            for left, right in pairs:
                a, b = labels[left], labels[right]
                if name in ("add", "imul"):
                    self.assertEqual(a[1], name)
                    self.assertEqual(a[1:], b[1:])
                    self.assertEqual(issue.WORK.index(b[0]) - issue.WORK.index(a[0]), 1)
                elif name == "span":
                    self.assertEqual(a[1:], b[1:])
                    self.assertEqual((a[0], b[0]), (0, 32))
                else:
                    axis = 1 if name == "chains" else 2
                    self.assertEqual([i for i in range(3) if a[i] != b[i]], [axis])
                    self.assertEqual((a[axis], b[axis]), issue.CHAINS if axis == 1 else issue.COPIES)
                x, y = issue.fixture(*a), issue.fixture(*b)
                self.assertNotEqual(x[0], y[0])
                self.assertEqual(x[1] == y[1], name == "copies")
                self.assertEqual(y[2] - x[2], 4194304 * (b[0] - a[0]))

    def test_schedule(self):
        study = issue.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.BRANCHES))
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:224], second[:224][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 336)
            for arm, count in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = issue.STUDY.prepare(root)
        cls.binary = root / "issue"

    def test_registration(self):
        self.assertEqual(self.plan, issue.STUDY.plan())

    def test_outputs(self):
        for args in issue.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["issue/" + issue.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (issue.fixture(*args)[1], b""))

    def test_reject_malformed_parameters(self):
        invalid = [bytes(n) for n in (0, 1, 2, 4)]
        for i, limit in enumerate((7, 2, 2)):
            invalid.extend(bytes(i) + bytes((b,)) + bytes(2 - i) for b in (limit, 255))
        for raw in invalid:
            with self.subTest(raw=raw):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_static_loops_and_instruction_count(self):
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
                    break  # Ignore padding after dispatch and the exit jump.
        header = blocks["_start"]
        self.assertEqual(header[7], ("mov", "(%rsi),%edi"))
        self.assertEqual(header[12:14], [("imul", "$0x4020100,%edi,%edi"), ("shr", "$0x18,%edi")])
        self.assertIn(("mov", "$0x400000,%ecx"), header)
        self.assertRegex(header[-1][1], r"^\*0x[0-9a-f]+\(,%rdi,8\)$")
        targets = []
        for n, chain, copy in issue.SAMPLES:
            name = f"loop_{n}_{chain}_{copy}"
            targets.append(starts[name])
            self.assertEqual(starts[name] % 256, 0)
            self.assertEqual(ends[name] - starts[name], 31 + 4 * n)
            body = blocks[name][:-1]
            dst = ",%rdx,%rdx" if chain == "imul" else ",%rdx"
            self.assertEqual(body[:6], [
                ("lea", "0x3(%rax),%rdx"), (chain, "$0x5" + dst), ("add", "$0x7,%rdx"),
                (chain, "$0xb" + dst), ("add", "$0xd,%rdx"),
                (copy, "%rdx,%rax" if copy == "mov" else "(%rdx),%rax")])
            self.assertEqual(body[6:-2], [("add", f"$0x{i + 1:x},%r{8 + i % 8}") for i in range(n)])
            self.assertEqual(body[-2:], [("dec", "%ecx"), ("jne", f"{starts[name]:x} <{name}>")])
            self.assertEqual(blocks[name][-1], ("jmp", f"{starts['finish']:x} <finish>"))
            actual = len(header) + len(body) * 4194304 + 1 + len(blocks["finish"])
            self.assertEqual(issue.fixture(n, chain, copy)[2], actual)
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        self.assertEqual(rodata.read_bytes(), pack("<28Q", *targets))
