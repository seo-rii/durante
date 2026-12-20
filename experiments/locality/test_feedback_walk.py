"""Check address equality and the distinct register dependencies in the linked loops."""
from pathlib import Path
from shutil import which
from struct import pack, unpack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import feedback_walk as study


def blocks(binary):
    """Collect the instructions up to each unconditional jump, skipping alignment padding."""
    text = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", binary], text=True)
    sections = {}
    current = None
    for line in text.splitlines():
        if line.endswith(">:"):
            current = sections.setdefault(line.split("<")[1][:-2], [])
        elif current is not None and ":" in line:
            words = line.split(":", 1)[1].split("#", 1)[0].split()
            current.append(words)
            if words[0] == "jmp":
                current = None
    return sections


class FeedbackWalk(TestCase):
    def test_small_tables_by_following_every_read(self):
        for n in (1, 16, 256):
            table = [(1664525 * i + 1013904223) & (n - 1) for i in range(n) for _ in range(4)]
            visits = 4 * n + 37
            row = total = prefixes = indices = positions = 0
            rows, columns = set(), set()
            for remaining in range(visits, 0, -1):
                column = ((remaining * 2654435761) & 0xffffffff) >> 30
                index = 4 * row + column
                row = table[index]
                rows.add(row)
                columns.add(column)
                total += row
                prefixes += total
                indices += index
                positions += indices
            self.assertEqual(rows, set(range(n)))
            self.assertEqual(columns, set(range(4)))
            self.assertEqual(study.answer(n, visits), pack("<5Q", row, total, prefixes, indices, positions))

    def test_one_instruction_count_and_same_reads_per_size(self):
        plan = study.plan()
        self.assertEqual(study.model.fingerprint(plan), study.REGISTRATION)
        specs = plan["cases"]
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 3)
        self.assertEqual({s["visits"] for s in specs}, {999_997})
        self.assertEqual({s["instructions"] for s in specs}, {26_534_340})
        self.assertLess(4 * study.ROWS * study.VISITS * (study.VISITS + 1) // 2, 1 << 64)
        for size, active in (("hot", 4096), ("local", 512 << 10), ("dispersed", 16 << 20)):
            group = [s for s in specs if s["size"] == size]
            self.assertEqual({s["active_bytes"] for s in group}, {active})
            self.assertEqual(len({s["expected_sha256"] for s in group}), 1)
            for s in group:
                data = study.stdin(s["form"], s["source"], size)
                mode = 2 * (s["form"] == "checked") + (s["source"] == "independent")
                self.assertEqual(unpack("<II", data), (mode, active // 16))

    @skipUnless(which("gcc") and which("ld"), "GCC and ld required")
    def test_additional_scales_keep_one_binary_and_the_same_addresses(self):
        sizes = {f"{1 << k}KiB": (1 << k) * 1024 // 16 for k in range(3, 14) if k != 9}
        self.assertEqual(study.SCALES, sizes)
        original = study.plan()
        with TemporaryDirectory() as tmp:
            plan, programs = study.prepare_scales(Path(tmp))
            self.assertEqual(study.model.fingerprint(plan), study.SCALE_REGISTRATION)
            self.assertEqual(plan["binary_sha256"], original["binary_sha256"])
            binary, = {case.binary for case in programs.values()}
            self.assertEqual(study.benchmark.sha(binary.read_bytes()), original["binary_sha256"])
            specs = plan["cases"]
            self.assertCountEqual((s["case"] for s in specs), programs.keys())
            self.assertEqual(len(specs), 40)
            inputs = {s["input_sha256"] for s in specs}
            self.assertEqual(len(inputs), 40)
            self.assertTrue(inputs.isdisjoint(s["input_sha256"] for s in original["cases"]))
            self.assertTrue(programs.keys().isdisjoint(s["case"] for s in original["cases"]))
            modes = ("copy-loaded", "copy-independent", "checked-loaded", "checked-independent")
            for s in specs:
                case = programs[s["case"]]
                rows = sizes[s["size"]]
                mode = modes.index(f"{s['form']}-{s['source']}")
                self.assertEqual(case.stdin, pack("<II", mode, rows))
                self.assertEqual(study.benchmark.sha(case.stdin), s["input_sha256"])
                self.assertEqual((s["active_bytes"], s["visits"]), (16 * rows, study.VISITS))
                self.assertEqual((s["instructions"], case.instructions), (study.INSTRUCTIONS,) * 2)
                # The last two words cover the sum and prefix sum of actual element indices.
                expected = study.answer(rows)
                self.assertEqual((s["expected_sha256"], case.stdout_sha256), (study.benchmark.sha(expected),) * 2)
                run = subprocess.run([case.binary], input=case.stdin, capture_output=True, check=True, timeout=20)
                self.assertEqual((run.stdout, run.stderr), (expected, b""), s["case"])

    @skipUnless(which("gcc") and which("ld"), "GCC and ld required")
    def test_native_output_and_invalid_inputs(self):
        with TemporaryDirectory() as tmp:
            plan, programs = study.prepare(Path(tmp))
            self.assertEqual(set(programs), {s["case"] for s in plan["cases"]})
            for s in plan["cases"]:
                case = programs[s["case"]]
                self.assertEqual(study.benchmark.sha(case.stdin), s["input_sha256"])
                run = subprocess.run([case.binary], input=case.stdin, capture_output=True, check=True, timeout=20)
                self.assertEqual((run.stdout, run.stderr), (study.answer(study.SIZES[s["size"]]), b""))
                self.assertEqual(study.benchmark.sha(run.stdout), case.stdout_sha256)
            for data in (b"", bytes(7), pack("<II", 4, 16), pack("<II", 1, 0),
                         pack("<II", 0, 3), pack("<II", 2, 1 << 21)):
                run = subprocess.run([case.binary], input=data, capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (1, b"", b""))

    @skipUnless(which("gcc") and which("ld") and which("objdump"), "GNU toolchain required")
    def test_linked_loop_counts_and_address_source(self):
        with TemporaryDirectory() as tmp:
            _, programs = study.prepare(Path(tmp))
            code = blocks(next(iter(programs.values())).binary)
        init, fill, done = code["_start"], code["fill"], code["done"]
        self.assertEqual((len(init), len(fill), len(done)), (23, 19, 17))
        self.assertEqual(fill[10][-1], "<fill>")
        for form in ("copy", "checked"):
            a, b = code[form], code[form + "_independent"]
            self.assertEqual(a[2], ["lea", "(%r11,%rcx,4),%rax"])
            self.assertEqual(b[2], ["lea", "(%r11,%rsi,4),%rax"])
            self.assertEqual(a[:2] + a[3:14], b[:2] + b[3:14])
            for name, loop in ((form, a), (form + "_independent", b)):
                self.assertEqual(len(loop), 16)
                self.assertEqual((loop[14][-1], loop[15][-1]), (f"<{name}>", "<done>"))
                if form == "copy":
                    self.assertEqual(loop[3:5], [["mov", "(%rdi,%rax,4),%r13d"], ["mov", "%r13d,%ecx"]])
                else:
                    self.assertEqual(loop[3], ["cmp", "%r12,%rax"])
                    self.assertEqual((loop[4][0], loop[4][-1]), ("jae", "<error>"))
                    self.assertEqual(loop[5], ["mov", "(%rdi,%rax,4),%ecx"])
                work = len(init) + 11 * study.ROWS + len(fill[11:]) + 15 * study.VISITS + 1 + len(done)
                self.assertEqual(work, study.INSTRUCTIONS)
