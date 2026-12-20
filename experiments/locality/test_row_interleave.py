"""Reconstruct the interleaved circuits and check the unmodified assembly."""
from pathlib import Path
from shutil import which
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase, skipUnless

from . import row_interleave as study


class RowInterleave(TestCase):
    def test_order_and_checksums_by_following_small_circuits(self):
        half = 128
        for order in study.ORDERS:
            for visits in (1, 2 * half, 8 * half + 37):
                first, raw, answer = study.encode(half, order, visits)
                links = memoryview(raw).cast("I")
                self.assertEqual(len(links), 2 * half)
                row, circuit = first, []
                for _ in links:
                    circuit.append(row)
                    row = links[row]
                self.assertEqual(row, first)
                for side, want in ((circuit[::2], list(range(half))),
                                   (circuit[1::2], list(reversed(range(half, 2 * half))))):
                    self.assertCountEqual(side, want)
                    self.assertEqual(side == want, order == "paired")
                    self.assertEqual(set(side[:64]) == set(want[:64]), order != "global")
                total = prefixes = distance = lengths = 0
                for _ in range(visits):
                    previous, row = row, links[row]
                    total += row
                    prefixes += total
                    distance += abs(row - previous)
                    lengths += distance
                if visits == 2 * half:
                    self.assertEqual(distance, 2 * half ** 2)
                self.assertEqual(answer, pack("<5Q", row, total, prefixes, distance, lengths))

    def test_twelve_inputs_share_one_instruction_count_and_three_answers(self):
        plan = study.plan()
        self.assertEqual(study.model.fingerprint(plan), study.REGISTRATION)
        specs = plan["cases"]
        self.assertEqual(len({s["case"] for s in specs}), 12)
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 3)
        self.assertEqual({s["instructions"] for s in specs}, {74_515_072})
        self.assertEqual({s["table_bytes"] for s in specs}, {36 << 20, 60 << 20})
        for s in specs:
            data = study.stdin(s["form"], s["width"], s["order"])
            self.assertEqual(len(data), 4096 + (4 << 20))
            self.assertEqual(unpack_from("<III", data), (int(s["form"] == "split"),
                                                         s["width"], study.ring(s["order"])[0]))

    @skipUnless(which("gcc") and which("ld"), "GCC and ld required")
    def test_registered_answers_on_both_assembly_paths(self):
        with TemporaryDirectory() as directory:
            plan, programs = study.prepare(Path(directory))
            self.assertEqual(set(programs), {s["case"] for s in plan["cases"]})
            for name, case in programs.items():
                # The assembly requests the entire table with a single read.
                with self.subTest(case=name), TemporaryFile() as source:
                    source.write(case.stdin)
                    source.seek(0)
                    run = subprocess.run([case.binary], stdin=source, capture_output=True, timeout=20, check=True)
                    self.assertEqual((run.stdout, run.stderr), (study.ring(name.split("-")[-1])[2], b""))
                    self.assertEqual(study.benchmark.sha(run.stdout), case.stdout_sha256)
