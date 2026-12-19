"""Check equal-work LCS controls independently of the bitset oracle."""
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

from . import ribbons, walk_measure as trial
from collect import Invalid


def by_rows(a, b):
    previous = [0] * (len(b) + 1)
    total = 0
    for left in a:
        row = [0]
        for j, right in enumerate(b):
            row.append(previous[j] + 1 if left == right else max(row[-1], previous[j + 1]))
        total += row[-1]
        previous = row
    return pack("<II", previous[-1], total)


class Ribbons(TestCase):
    def test_small_binary_words(self):
        for n in range(1, 6):
            words = [bytes(bits) for bits in product(range(2), repeat=n)]
            for a, b in product(words, repeat=2):
                self.assertEqual(ribbons.expected(a, b), by_rows(a, b))

    def test_physical_work_and_matches(self):
        counts = {256: 722982, 768: 6494246, 1536: 25964582}
        for n, rate, pattern in product(counts, ("low", "half"), ("regular", "random")):
            with self.subTest(n=n, rate=rate, pattern=pattern):
                branch, select = [ribbons.fixture(n, rate, pattern, u) for u in ("branch", "select")]
                raw, out, work = branch
                self.assertEqual(raw[:3], pack("<BH", 0, n))
                self.assertEqual(select, (b"\x01" + raw[1:], out, work))
                self.assertEqual(work, counts[n])
                a, b = raw[3:3+n], raw[3+n:]
                self.assertEqual((len(a), len(b)), (n, n))
                ma, mb = Counter(a), Counter(b)
                matches = sum(ma[x] * mb[x] for x in ma)
                self.assertEqual(matches, n * n // 2 if rate == "half" else n * n // 8 if pattern == "random" else 0)
                if pattern == "random":
                    self.assertNotEqual(a, b)
                    for word in (a, b):
                        self.assertGreater(sum(x != y for x, y in zip(word, word[2:])), n // 4)
                elif rate == "half":
                    self.assertEqual((a, b), (b"\0\1" * (n // 2), b"\1\0" * (n // 2)))
                    self.assertEqual(out, pack("<II", n - 1, (n - 1) * (n + 2) // 2))
                else:
                    self.assertEqual(out, bytes(8))
                if n == 256:
                    self.assertEqual(out, by_rows(a, b))

    def test_invalid_parameters(self):
        for i, bad in ((0, 256.0), (0, 0), (0, True), (1, "dense"), (2, ""), (3, None)):
            args = list(ribbons.SAMPLES[0])
            args[i] = bad
            with self.assertRaises(Invalid):
                ribbons.fixture(*args)

    def test_schedule_and_pairs(self):
        study = ribbons.STUDY
        rows = {ribbons.label(*s): s for s in ribbons.SAMPLES}
        self.assertEqual(len(rows), 24)
        self.assertTrue(study.isolated_timer)
        self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.RESIDENT))
        self.assertEqual(set(study.labels()), {"ribbons/" + k for k in rows})
        first, second = (study.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(second, first[:192][::-1] + first[192:240][::-1] + first[240:][::-1])
        for order in (first, second):
            self.assertEqual(len(order), 288)
            for arm, n in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, side in order if side == arm), dict.fromkeys(study.labels(), n))
        axes = dict(sizes=ribbons.SIZES, rates=ribbons.RATES, patterns=ribbons.PATTERNS, updates=ribbons.UPDATES)
        pairs = ribbons.comparisons()
        self.assertEqual(pairs.keys(), axes.keys())
        for i, (key, levels) in enumerate(axes.items()):
            self.assertEqual(len(pairs[key]), 16 if i == 0 else 12)
            self.assertEqual(len({frozenset(pair) for pair in pairs[key]}), len(pairs[key]))
            for left, right in pairs[key]:
                a, b = rows[left], rows[right]
                self.assertEqual([j for j in range(4) if a[j] != b[j]], [i])
                self.assertEqual(levels.index(b[i]), levels.index(a[i]) + 1)


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = ribbons.STUDY.prepare(root)
        cls.binary = root / "ribbons"

    def check_output(self, raw, out, code=0):
        result = subprocess.run([self.binary], input=raw, capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (code, out, b""))

    def test_registered_outputs(self):
        self.assertEqual(self.plan, ribbons.STUDY.plan())
        for args in ribbons.SAMPLES:
            case = self.cases["ribbons/" + ribbons.label(*args)]
            self.assertEqual(case.binary, self.binary)
            self.check_output(case.stdin, ribbons.fixture(*args)[1])

    def test_boundaries_and_malformed_inputs(self):
        for mode in range(2):
            for a, b in ((b"\0", b"\xff"), (b"\xff", b"\xff"), (b"abcd", b"dcba"),
                         (b"abbaba", b"bbaabb"), (b"A" * 1536, b"A" * 1536)):
                self.check_output(pack("<BH", mode, len(a)) + a + b, ribbons.expected(a, b))
        for raw in (b"", b"\0\1", pack("<BH", 0, 0), pack("<BH", 1, 1537) + bytes(3074),
                    pack("<BH", 2, 1) + b"aa", pack("<BH", 0, 2) + b"xyz",
                    pack("<BH", 1, 1) + b"xyz", pack("<BH", 0, 1536) + bytes(3073)):
            self.check_output(raw, b"", 1)

    @skipUnless(which("objdump") and which("objcopy"), "requires GNU binutils")
    def test_dispatch_and_equal_dynamic_instruction_counts(self):
        # A misrouted treatment would give the right answer and the right count.
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        parts = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        blocks, addresses = {}, {}
        for addr, name, code in zip(parts[1::3], parts[2::3], parts[3::3], strict=True):
            addresses[name] = int(addr, 16)
            ops = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
            # Skip any alignment padding after an unconditional jump.
            blocks[name] = ops[:next((i + 1 for i, op in enumerate(ops) if op[0] == "jmp"), len(ops))]
        table = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, table], check=True)
        self.assertEqual(table.read_bytes(), pack("<QQ", addresses["branch"], addresses["select"]))
        self.assertEqual(blocks["_start"][-1], ("jmp", "*(%rdx,%rdi,8)"))
        self.assertEqual((len(blocks["_start"]), len(blocks["finish"])), (25, 12))
        self.assertEqual(blocks["branch"], blocks["select"])
        self.assertEqual(len(blocks["branch"]), 4)
        branch, select = blocks["branch_cell"], blocks["select_cell"]
        self.assertEqual([op for op, _ in branch], ["mov", "inc", "cmp", "jne", "mov", "jmp"])
        self.assertTrue(branch[3][1].endswith("<different>"))
        self.assertTrue(branch[5][1].endswith("<store>"))
        self.assertEqual(blocks["different"], select[2:4])
        self.assertEqual([op for op, _ in select[:6]], ["mov", "inc", "cmp", "cmovb", "cmp", "cmove"])
        self.assertEqual(len(branch), 4 + len(blocks["different"]))
        for name, tail in (("branch", blocks["store"]), ("select", select[6:])):
            self.assertEqual([op for op, _ in tail],
                             ["mov", "mov", "inc", "cmp", "jb", "add", "inc", "cmp", "jb", "jmp"])
            self.assertTrue(tail[4][1].endswith(f"<{name}_cell>"))
            self.assertTrue(tail[8][1].endswith(f"<{name}>"))
            self.assertTrue(tail[9][1].endswith("<finish>"))
