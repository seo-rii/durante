from fractions import Fraction
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import replay

HERE = Path(__file__).resolve().parent


class StoreControlTests(unittest.TestCase):
    def test_inclusive_and_mixed_relative_limits(self):
        compare = replay.compare_limit
        self.assertEqual(compare([10, 12], [6, 8], Fraction(2), 2), "correct_ac")
        self.assertEqual(compare([12, 13], [6], Fraction(2), 2), "native_mixed")
        self.assertEqual(compare([13, 15], [6], Fraction(2), 2), "false_ac")
        self.assertEqual(compare([11, 12], [6, 8], Fraction(5, 2), 2), "false_tle")

    def test_registered_inputs_with_independent_dp(self):
        proto = json.loads((HERE / "protocol.json").read_text())
        for base in proto["bases"]:
            coins = [base ** k for k in range(6)]
            table = [0]
            for value in range(1, 350):
                table.append(1 + min(table[value - c] for c in coins if c <= value))
                _, answer = replay.prepare["case_data"](value, base)
                self.assertEqual(int(answer), table[value])

    def test_unordered_unreachable_and_zero_amounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "accumulator"
            subprocess.run(["g++", "-std=c++20", "-O2", HERE / "accumulator.cpp", "-o", elf], check=True)
            for stdin, expected in [(b"0 1\n3\n", b"0\n"), (b"7 2\n6 4\n", b"-1\n"),
                                    (b"8 3\n5 4 1\n", b"2\n")]:
                self.assertEqual(subprocess.check_output([elf], input=stdin), expected)


if __name__ == "__main__":
    unittest.main()
