"""Check the variable-length code with an independent bit-string decoder."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import codebook as study, default_model as model
from collect import Invalid


def header(width, count=1):
    return pack("<II", width, count)


class Codebook(TestCase):
    def test_msb_first_symbols_and_equal_length_sequences(self):
        for width, count, seed in ((8, 1, 1), (9, 37, 23), (14, 71, 2**32 - 1), (19, 239, 713)):
            sequences = []
            for order in ("local", "global"):
                raw, answer = study.stream(width, order, count, seed)
                self.assertEqual(raw[:8], header(width, count))
                bits = "".join(f"{byte:08b}" for byte in raw[8:])
                lengths = []
                pos = score = 0
                for i in range(1, count + 1):
                    long = bits[pos] == "1"
                    size = width if long else width - 1
                    end = pos + size
                    self.assertLessEqual(end, len(bits))
                    rank = int(bits[pos + 1:end], 2)
                    if order == "local":
                        self.assertLess(rank, 32)
                    symbol = rank + (2 ** (width - 2) if long else 0)
                    score += i * (symbol + 1)
                    lengths.append(size)
                    pos = end
                self.assertEqual(bits[pos:], "0" * (-pos % 8))
                self.assertEqual(answer, f"{score} {pos}\n".encode())
                sequences.append(lengths)
            self.assertEqual(sequences[0], sequences[1])

    def test_invalid_parameters(self):
        for width, count, seed in ((7, 1, 1), (20, 1, 1), (8, 0, 1), (8, 524289, 1),
                                   (8, 1, 0), (8, 1, 2**32)):
            with self.assertRaises(Invalid):
                study.stream(width, "local", count, seed)
        with self.assertRaises(Invalid):
            study.stream(8, "other", 1, 1)
        with self.assertRaises(Invalid):
            study.generate(9, "global")

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_registered_solvers_and_bit_boundaries(self):
        builds = ("gcc-tree", "gcc-table", "rust-tree", "rust-table")
        samples = {(b, order): study.generate(b, order) for b, order in product((8, 14, 19), ("local", "global"))}
        labels = [f"{build}/{b}/{order}" for build in builds for b, order in samples]
        self.assertCountEqual(study.labels(), labels)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, cases = study.prepare(root)
            self.assertEqual(model.fingerprint(plan), study.REGISTRATION)
            self.assertCountEqual(cases.keys(), labels)
            self.assertEqual(len({c.stdin for c in cases.values()}), 6)
            self.assertEqual(len({c.stdout_sha256 for c in cases.values()}), 6)
            for (b, order), (data, answer) in samples.items():
                self.assertEqual(data[:8], header(b, 262144))
                for build in builds:
                    case = cases[f"{build}/{b}/{order}"]
                    self.assertEqual(case.stdin, data)
                    self.assertEqual(case.stdout_sha256, sha256(answer).hexdigest())

            maximum = 524288
            all_long = header(19, maximum) + b"\xff" * (maximum * 19 // 8)
            answer = f"{393216 * maximum * (maximum + 1) // 2} {19 * maximum}\n".encode()
            good = [*samples.values(), (all_long, answer), (header(8) + b"\x00", b"1 7\n"),
                    (header(8, 2) + b"\x7e\xfc", b"192 14\n"),
                    (header(8, 2) + b"\x01\xfe", b"385 15\n"),
                    (header(8, 2) + b"\x80\xff", b"449 16\n"),
                    (header(9) + b"\x7f", b"128 8\n"),
                    (header(19) + b"\xff\xff\xe0", b"393216 19\n")]
            bad = [b"", all_long + b"\0", all_long[:-1], header(8)[:7], header(7) + b"\0", header(20) + bytes(3),
                   header(8, 0), header(8, 524289) + b"\x80" * 524289,
                   header(8), header(8, 2) + b"\xff", header(9) + b"\x80",
                   header(8) + b"\xff\0", header(8) + b"\x01", header(9) + b"\x80\x40"]
            for build in builds:
                for data, answer in good:
                    run = subprocess.run([root / build], input=data, capture_output=True, check=True, timeout=20)
                    self.assertEqual((run.stdout, run.stderr), (answer, b""), (build, data[:12]))
                for data in bad:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=20)
                    self.assertGreater(run.returncode, 0, (build, data[:12]))
                    self.assertEqual(run.stdout, b"")
