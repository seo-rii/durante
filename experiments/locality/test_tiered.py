"""Check the parent addresses, tree reductions and emitted loops."""
from array import array
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import tiered, walk_measure as trial
from collect import Invalid


class Tiered(TestCase):
    def test_direct_reductions(self):
        for size, (n, passes) in enumerate(((512, 4864), (32768, 43), (1048576, 1))):
            for split, buffer in enumerate(("linked", "split")):
                tree = array("Q", range(n, 0, -1))
                dest = array("Q", [0]) * (n // 2) if split else tree

                def sweep():
                    total = 0
                    for leaf in range(n // 2, n, 4):
                        child = leaf
                        while child > 1:
                            sibling = child ^ 1
                            dest[child // 2] = min(tree[child], tree[sibling])
                            child //= 2
                        total += dest[1]
                    return total

                total = sweep()
                if passes > 1:
                    # The second pass starts and ends in the same state.
                    after_first = dest[:]
                    total += (passes - 1) * sweep()
                    self.assertEqual(after_first, dest)
                edge = []
                index = n // 4
                while index:
                    edge.append(dest[index])
                    index //= 2
                self.assertTrue(2000000 <= passes * (n // 8) * len(edge) <= 4000000)
                for mode, bounds in enumerate(("plain", "checked")):
                    with self.subTest(n=n, buffer=buffer, bounds=bounds):
                        raw, answer, _ = tiered.fixture(n, buffer, bounds)
                        self.assertEqual(raw, bytes((size, split, mode)))
                        self.assertEqual(answer, pack(f"<{len(edge) + 1}Q", total, *edge))

    def test_invalid_dimensions(self):
        for i, value in ((0, 512.0), (0, 1024), (1, "shared"), (2, "guard")):
            args = list(tiered.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                tiered.fixture(*args)

    def test_comparison_axes(self):
        samples = {tiered.label(*args): args for args in tiered.SAMPLES}
        self.assertEqual(len(samples), 12)
        axes = dict(sizes=tiered.SIZES, buffers=tiered.BUFFERS, bounds=tiered.BOUNDS)
        contrasts = tiered.comparisons()
        self.assertEqual(contrasts.keys(), axes.keys())
        for i, (name, axis) in enumerate(axes.items()):
            pairs = contrasts[name]
            self.assertEqual(len(pairs), 8 if i == 0 else 6)
            self.assertEqual(len({tuple(pair) for pair in pairs}), len(pairs))
            for left, right in pairs:
                a, b = samples[left], samples[right]
                self.assertEqual([j for j in range(3) if a[j] != b[j]], [i])
                self.assertEqual(axis.index(b[i]) - axis.index(a[i]), 1)
                x, y = (tiered.fixture(*args) for args in (a, b))
                self.assertEqual([j for j in range(3) if x[0][j] != y[0][j]], [i])
                self.assertEqual(x[1] == y[1], i == 2)
                self.assertEqual(x[2] == y[2], i != 0)

    def test_schedule(self):
        study = tiered.STUDY
        self.assertTrue(study.isolated_timer)
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:96], second[:96][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 144)
            for arm, count in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, kind in order if kind == arm), dict.fromkeys(study.labels(), count))


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = tiered.STUDY.prepare(root)
        cls.binary = root / "tiered"

    def test_registration(self):
        self.assertEqual(self.plan, tiered.STUDY.plan())

    def test_outputs(self):
        for args in tiered.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["tiered/" + tiered.label(*args)]
                result = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((result.stdout, result.stderr), (tiered.fixture(*args)[1], b""))

    def test_reject_malformed_parameters(self):
        invalid = [bytes(n) for n in (0, 1, 2, 4)]
        for i, count in enumerate((3, 2, 2)):
            for value in (count, 255):
                invalid.append(bytes(i) + bytes([value]) + bytes(2 - i))
        for raw in invalid:
            with self.subTest(raw=raw):
                result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_static_checks_addresses_and_instruction_counts(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        addresses, blocks = {}, {}
        for addr, name, code in zip(labels[1::3], labels[2::3], labels[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
        rodata = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, rodata], check=True)
        self.assertEqual(rodata.read_bytes(), pack("<2Q6I", addresses["plain_pass"], addresses["checked_pass"],
                                                   512, 4864, 32768, 43, 1048576, 1))
        self.assertEqual(blocks["_start"][14:18], [
            ("lea", "0x8(%r8),%r9d"), ("xor", "%eax,%eax"), ("cmpb", "$0x0,0x1(%rsi)"), ("cmove", "%eax,%r9d")])
        self.assertEqual(blocks["dispatch"][:3], [("shr", "%r8d"), ("mov", "%r8d,%r11d"), ("shr", "%r11d")])
        self.assertRegex(blocks["dispatch"][-1][1], r"^\*0x[0-9a-f]+\(,%r15,8\)$")

        def jump(op, target):
            return op, f"{addresses[target]:x} <{target}>"

        fixed = sum(len(blocks[k]) for k in ("_start", "dispatch", "report", "finish"))
        for mode in ("plain", "checked"):
            self.assertEqual(addresses[mode] % 64, 0)
            self.assertEqual(blocks[mode + "_pass"], [("mov", "%r11d,%r13d")])
            # The branch over padding is the last executed path setup instruction.
            self.assertEqual(blocks[mode + "_path"][:2], [("mov", "%r13d,%ecx"), jump("jmp", mode)])
            check = jump("jae", "invalid") if mode == "checked" else ("test", "%ecx,%ecx")
            self.assertEqual(blocks[mode], [("cmp", "%r8d,%ecx"), check])
            body = blocks[mode + "_body"]
            self.assertEqual(body[:9], [
                ("lea", "(%rcx,%rcx,1),%edx"), ("lea", "(%rcx,%r9,1),%r14d"),
                ("mov", "(%rdi,%rdx,8),%rax"), ("mov", "0x8(%rdi,%rdx,8),%rbx"),
                ("cmp", "%rbx,%rax"), ("cmova", "%rbx,%rax"), ("mov", "%rax,(%rdi,%r14,8)"),
                ("shr", "%ecx"), jump("jne", mode)])
            self.assertEqual(body[9:], [
                ("add", "%rax,%r12"), ("add", "$0x2,%r13d"), ("cmp", "%r8d,%r13d"), jump("jb", mode + "_path"),
                ("dec", "%r10d"), jump("jne", mode + "_pass"), jump("jmp", "report")])
            for n, passes in zip(tiered.SIZES, tiered.PASSES, strict=True):
                paths = range(n // 4, n // 2, 2)
                depth = paths[0].bit_length()
                self.assertEqual(depth, paths[-1].bit_length())
                visit = len(blocks[mode]) + body.index(jump("jne", mode)) + 1
                path = 2 + depth * visit + 4
                total = fixed + n * len(blocks["fill"]) + depth * len(blocks["collect"])
                total += passes * (1 + len(paths) * path + 2) + 1
                for buffer in tiered.BUFFERS:
                    self.assertEqual(tiered.fixture(n, buffer, mode)[2], total)
