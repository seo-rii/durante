"""Check exact sparse page coverage, update counts and address liveness."""
from collections import Counter
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import scatter, walk_measure as trial
from collect import Invalid


def simulate(pages, n):
    gap = 16384 // pages
    mask = ((16384 - gap) << 10) | 1023
    state = 0x6d2b79f5
    counts = {}
    total = pairs = 0
    for _ in range(n):
        state ^= state * 8192 % 2**32
        state ^= state // 131072
        state ^= state * 32 % 2**32
        index = (state // 256) & mask
        old = counts.get(index, 0)
        pairs += old
        counts[index] = old + 1
        total += index
    return pack("<IIQQ", state, counts[index], total, pairs), {i // 1024 for i in counts}


class Scatter(TestCase):
    def test_pages_and_old_values(self):
        for i, pages in enumerate((16, 64, 128, 512, 2048, 16384)):
            for j, n in enumerate((65536, 262144)):
                answer, visited = simulate(pages, n)
                self.assertEqual(len(visited), 16069 if (pages, n) == (16384, 65536) else pages)
                self.assertLessEqual(visited, set(range(0, 16384, 16384 // pages)))
                for k, form in enumerate(("indexed", "pointer")):
                    with self.subTest(pages=pages, n=n, form=form):
                        raw, output, instructions = scatter.fixture(pages, n, form)
                        self.assertEqual(raw, f"{i}{j}{k}".encode("ascii"))
                        self.assertEqual(output, answer)
                        self.assertEqual(instructions, 43 + 21 * n)

    def test_invalid_dimensions(self):
        for i, value in ((0, 8), (0, 16.0), (1, 65536.0), (1, -1), (2, "indirect")):
            args = list(scatter.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                scatter.fixture(*args)

    def test_pair_registration(self):
        plan = scatter.STUDY.plan()
        items = {scatter.label(*args): args for args in scatter.SAMPLES}
        self.assertEqual(len(items), 24)
        self.assertEqual(set(plan["samples"]), set(items))
        self.assertEqual(plan["comparisons"], scatter.comparisons())
        axes = {"footprints": 20, "sizes": 12, "forms": 12}
        self.assertEqual({k: len(v) for k, v in plan["comparisons"].items()}, axes)
        for i, (key, count) in enumerate(axes.items()):
            pairs = plan["comparisons"][key]
            self.assertEqual(len({frozenset(row) for row in pairs}), count)
            for left, right in pairs:
                a, b = items[left], items[right]
                self.assertEqual([j for j in range(3) if a[j] != b[j]], [i])
                values = scatter.AXES[i]
                self.assertEqual(values.index(b[i]), values.index(a[i]) + 1)
                x, y = (plan["samples"][k] for k in (left, right))
                self.assertNotEqual(x["stdin"], y["stdin"])
                self.assertEqual(x["stdout"] == y["stdout"], key == "forms")
                self.assertEqual(x["instructions"] == y["instructions"], key != "sizes")

    def test_schedule(self):
        study = scatter.STUDY
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.TRAFFIC))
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
        cls.plan, cls.cases = scatter.STUDY.prepare(root)
        cls.binary = root / "scatter"

    def test_exact_output(self):
        self.assertEqual(self.plan, scatter.STUDY.plan())
        for args in scatter.SAMPLES:
            with self.subTest(args=args):
                case = self.cases["scatter/" + scatter.label(*args)]
                p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (scatter.fixture(*args)[1], b""))

    def test_bad_controls(self):
        for raw in (b"", b"00", b"000\n", b"600", b"700", b"800", b"020", b"002", b"00\xff", b"\0\0\0"):
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("nm"), "requires objdump and nm")
    def test_matched_loops(self):
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        addresses = {name: int(a, 16) for a, name in re.findall(r"(?m)^([0-9a-f]+) \w (\w+)$", symbols)}
        self.assertEqual(addresses["table"] % 4096, 0)
        self.assertEqual(addresses["result"] - addresses["table"], 64 << 20)
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        labels = re.split(r"(?m)^[0-9a-f]+ <(\w+)>:$", text)
        blocks = {k: re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", v)
                  for k, v in zip(labels[1::2], labels[2::2], strict=True)}
        self.assertEqual([op for op, _ in blocks["_start"]].index("jmp") + 1, 24)
        self.assertEqual(len(blocks["finish"]), 18)
        self.assertEqual(blocks["loop_indexed"][:14], blocks["loop_pointer"][:14])
        for form, clobber, address in (("indexed", "%r13d", "(%r8,%r10,4)"), ("pointer", "%r10d", "(%r13)")):
            key = "loop_" + form
            self.assertEqual(addresses[key] % 64, 0)
            loop = blocks[key][:22]
            ops = "mov shl xor mov shr xor mov shl xor mov shr and add lea xor mov add add mov sub jne jmp"
            self.assertEqual([op for op, _ in loop], ops.split())
            self.assertEqual(loop[13][1], "(%r8,%r10,4),%r13")
            self.assertEqual(loop[14][1], f"{clobber},{clobber}")
            self.assertEqual(loop[15][1].replace("0x0(", "("), address + ",%edi")
            self.assertEqual(loop[18][1].replace("0x0(", "("), "%edi," + address)
            self.assertTrue(loop[20][1].endswith("<" + key + ">"))
            self.assertTrue(loop[21][1].endswith("<finish>"))
