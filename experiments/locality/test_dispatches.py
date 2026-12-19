"""Check dispatch frequencies, full prefix sums and matched indirect transfers."""
from collections import Counter
from functools import cache
from itertools import accumulate, product
from pathlib import Path
import platform
import re
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import dispatches as study, walk_measure as trial
from collect import Invalid


@cache
def decode(payload):
    bits = "".join(f"{byte:08b}"[::-1] for byte in payload)
    return bytes(int(bits[i:i+3][::-1], 2) for i in range(0, len(bits), 3))


@cache
def brute(payload):
    values = bytes(i + 1 for i in decode(payload))
    visits = values * (2097152 // len(values))
    return pack("<QQ", sum(visits), sum(accumulate(visits)))


class Dispatches(TestCase):
    def test_paired_capture_changes_only_the_dispatch_delay(self):
        study_result = study.STUDY.registered_score()
        self.assertEqual(study_result["launches"], 2304)
        a, b = (study_result["arms"][key] for key in ("base", "plus"))
        self.assertEqual((a["absolute"]["within"]["130"], b["absolute"]["within"]["130"]), (0, 89))
        self.assertEqual((a["layouts"]["error"]["within"]["130"], b["layouts"]["error"]["within"]["130"]),
                         (36, 44))
        for run in trial.revision.read(study.ARCHIVE):
            by_case = {}
            for row in run["rows"]:
                if row["arm"] == "native":
                    continue
                counters = {k: row[k] for k in ("instructions", "locality", "rep_locality", "movs_bytes",
                                               "stos_bytes", "movs_entries", "stos_entries")}
                counters["activity"] = row["activity"].copy()
                delay = counters["activity"].pop("load_delay_x4")
                self.assertEqual(row["arm"] == "base", delay == 0)
                self.assertLessEqual(delay, 2048 * row["activity"]["blocks"])
                self.assertEqual(counters, by_case.setdefault(row["case"], counters))
            self.assertEqual(len(by_case), 96)
        for arm in (a, b):
            for pair in arm["timings"].values():
                self.assertEqual(len({ns for row in pair for ns in row["estimates"]}), 1)

    def test_tape_and_prefixes(self):
        for layout, route, pattern, n, form in study.SAMPLES:
            raw, answer, count = study.fixture(layout, route, pattern, n, form)
            mode = {"memory": 0, "register": 2, "guard": 4}[route] + (form == "call")
            mode += 6 if layout == "shifted" else 0
            self.assertEqual(raw[:2], bytes((n == 8192, mode)))
            self.assertLessEqual(len(raw), 3074)
            tape = decode(raw[2:])
            self.assertEqual(len(tape), n)
            expected = {0: n} if pattern == "fixed" else dict.fromkeys(range(8), n // 8)
            self.assertEqual(Counter(tape), expected)
            if pattern == "cycle":
                self.assertEqual(tape, bytes(range(8)) * (n // 8))
            if pattern == "blocked":
                self.assertEqual(tape, b"".join(bytes([i]) * 4 for i in range(8)) * (n // 32))
            if pattern == "shuffled":
                self.assertNotEqual(tape[:n // 2], tape[n // 2:])
            self.assertEqual(answer, brute(raw[2:]))
            extra = {"memory": 0, "register": 1, "guard": 3}[route]
            self.assertEqual(count, {256: 18876359, 8192: 18936871}[n] + 2097152 * extra)

    def test_registration_and_comparisons(self):
        plan = study.STUDY.plan()
        labels = {study.label(*args): args for args in study.SAMPLES}
        self.assertEqual(len(labels), 96)
        self.assertEqual(plan["samples"].keys(), labels.keys())
        self.assertEqual(plan["comparisons"], study.comparisons())
        # All original aligned cases retain their byte-for-byte
        # registrations, including names, answers and instruction counts.
        original = {k: v for k, v in plan["samples"].items() if labels[k][0] == "aligned"}
        self.assertEqual(trial.model.fingerprint(original),
                         "1426387ddc2951eff1c7f2c29a1dfb5c64d119415d6b6f85e0f661f14dc4bff2")
        for name, axis in (("layouts", 0), ("register", 1), ("guard", 1), ("targets", 2), ("runs", 2),
                           ("order", 2), ("sizes", 3), ("forms", 4)):
            pairs = plan["comparisons"][name]
            self.assertEqual(len(pairs), (48, 32, 24, 48, 48)[axis])
            self.assertEqual(len({k for pair in pairs for k in pair}), 2 * len(pairs))
            for a, b in pairs:
                self.assertEqual([i for i in range(5) if labels[a][i] != labels[b][i]], [axis])
                x, y = (study.fixture(*labels[z]) for z in (a, b))
                self.assertEqual(x[2] == y[2], axis in (0, 2, 4))
                if axis in (0, 1, 4):
                    self.assertEqual(x[0][2:], y[0][2:])
                    self.assertEqual(x[1], y[1])
                    if axis == 0:
                        self.assertEqual(b, "shifted/" + a)
                        self.assertEqual(y[0][1] - x[0][1], 6)
                    if axis == 1:
                        self.assertEqual(labels[b][1], name)
                        self.assertEqual(y[2] - x[2], 2097152 if name == "register" else 4194304)
                elif name in ("runs", "order"):
                    self.assertEqual(x[1][:8], y[1][:8])
                    self.assertNotEqual(x[1][8:], y[1][8:])

    def test_schedule(self):
        self.assertTrue(study.STUDY.isolated_timer)
        first, second = (study.STUDY.schedule(cpu) for cpu in trial.CPUS)
        self.assertEqual(first[:768], second[:768][::-1])
        for schedule in (first, second):
            self.assertEqual(len(schedule), 1152)
            for arm, n in (("native", 8), ("base", 2), ("plus", 2)):
                self.assertEqual(Counter(k for k, a in schedule if a == arm), dict.fromkeys(study.STUDY.labels(), n))

    def test_invalid_dimensions(self):
        for i, value in ((0, "other"), (1, "direct"), (2, "unknown"), (3, 256.0), (3, 2048), (4, "other")):
            args = list(study.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                study.fixture(*args)


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("as") and which("ld"),
            "requires Linux x86-64 and GNU binutils")
class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.plan, cls.cases = study.STUDY.prepare(root)
        cls.binary = root / study.SOURCE.stem

    def test_outputs(self):
        self.assertEqual(self.plan, study.STUDY.plan())
        for case in self.cases.values():
            p = subprocess.run([self.binary], input=case.stdin, capture_output=True, check=True, timeout=10)
            self.assertEqual((p.stdout, p.stderr), (brute(case.stdin[2:]), b""))
        # Exercise each individual entry with no help from balanced frequencies.
        for mode in range(12):
            for i in range(8):
                payload = (i * 0x249249).to_bytes(3, "little") * 32
                p = subprocess.run([self.binary], input=bytes((0, mode)) + payload, capture_output=True,
                                   check=True, timeout=10)
                self.assertEqual((p.stdout, p.stderr), (brute(payload), b""))

    def test_bad_input(self):
        invalid = [b"", b"\0", b"\0\0", b"\2\0" + bytes(96), b"\0\x0c" + bytes(96), b"\1\1" + bytes(96)]
        for n in study.SIZES:
            raw = study.fixture("aligned", "memory", "cycle", n, "jump")[0]
            invalid.extend((raw[:-1], raw + b"\0"))
        for raw in invalid:
            p = subprocess.run([self.binary], input=raw, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""))

    @skipUnless(which("objdump") and which("objcopy") and which("nm"), "requires GNU binutils")
    def test_tables_handlers_and_counts(self):
        text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", self.binary], text=True)
        sections = re.split(r"(?m)^([0-9a-f]+) <(\w+)>:$", text)
        addresses, blocks = {}, {}
        for addr, name, code in zip(sections[1::3], sections[2::3], sections[3::3], strict=True):
            addresses[name] = int(addr, 16)
            blocks[name] = re.findall(r"(?m)^\s*[0-9a-f]+:\s+(\w+)[ \t]*(.*)$", code)
        tables = self.binary.with_suffix(".rodata")
        subprocess.run(["objcopy", "-j", ".rodata", "-O", "binary", self.binary, tables], check=True)
        symbols = subprocess.check_output(["nm", self.binary], text=True)
        data = {name: int(a, 16) for a, name in re.findall(r"(?m)^([0-9a-f]+) r (\w+)$", symbols)}
        layouts = ("aligned", "shifted")
        routes = ("memory", "register", "guard")
        groups = ("memory_jump", "register_jump", "guard_jump", "call")
        targets = [addresses[f"{layout}_{prefix}{i}"] for layout, prefix, i in product(layouts, groups, range(8))]
        selected = [data[f"{layout}_{prefix}"] for layout in layouts
                    for prefix in ("memory_jump", "call", "register_jump", "call", "guard_jump", "call")]
        entries = [addresses[f"loop_{r}_{f}"] for r, f in product(routes, ("jump", "call"))]
        # The two layouts enter identical branch sites using different tables.
        self.assertEqual(tables.read_bytes(), pack("<88Q4I", *targets, *selected, *entries, *entries,
                                                  256, 8192, 96, 3072))
        self.assertEqual(len(set(targets)), 64)
        self.assertEqual([len(blocks[k]) for k in ("_start", "packed", "unpack", "finish")], [19, 2, 10, 12])
        self.assertEqual(blocks["_start"][11], ("mov", f"0x{data['tables']:x}(,%r15,8),%r11"))
        self.assertEqual(blocks["dispatch"][5], ("mov", "$0x200000,%edx"))
        self.assertEqual(blocks["dispatch"][6], ("jmp", f"*0x{data['entries']:x}(,%r15,8)"))
        for route, form in product(routes, ("jump", "call")):
            method = f"{route}_{form}"
            op = "jmp" if form == "jump" else "call"
            self.assertEqual(addresses["loop_" + method] % 64, 0)
            loop = blocks["loop_" + method]
            self.assertEqual(len(loop), {"memory": 2, "register": 3, "guard": 5}[route])
            self.assertEqual(loop[0], ("movzbl", "(%rsi,%rcx,1),%eax"))
            if route == "memory":
                self.assertEqual(loop[1], (op, "*(%r11,%rax,8)"))
            else:
                if route == "guard":
                    self.assertEqual(loop[1], ("cmp", "$0x7,%eax"))
                    self.assertEqual(loop[2], ("ja", f"{addresses['invalid']:x} <invalid>"))
                self.assertEqual(loop[-2], ("mov", "(%r11,%rax,8),%rax"))
                self.assertEqual(loop[-1], (op, "*%rax"))
            tail = blocks["next_" + method]
            self.assertEqual([op for op, _ in tail[:5]], ["inc", "and", "sub", "jne", "jmp"])
            self.assertTrue(tail[3][1].endswith("<loop_" + method + ">"))
            self.assertTrue(tail[4][1].endswith("<finish>"))
        for layout, prefix in product(layouts, groups):
            for i in range(8):
                name = f"{layout}_{prefix}{i}"
                self.assertEqual(addresses[name] & 15, i if layout == "shifted" else 0)
                if layout == "shifted":
                    self.assertEqual(addresses[name] & 31, i)
                body = blocks[name]
                self.assertEqual(body[:2], [("add", f"$0x{i + 1},%r8"), ("add", "%r8,%r9")])
                if prefix == "call":
                    self.assertEqual(body[2], ("ret", ""))
                else:
                    target = "next_" + prefix
                    self.assertEqual(body[2], ("jmp", f"{addresses[target]:x} <{target}>"))
