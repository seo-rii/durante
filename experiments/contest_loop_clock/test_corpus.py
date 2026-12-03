"""Validate the registered history, crossed holdout and original executable answers."""
from collections import Counter
from hashlib import file_digest, sha256
import json
from math import gcd
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

from corpus import HERE, SOLVERS, cases, export

PAYLOAD_SHA256 = "b6c2712f66f5ae825b77b25dba19718b5cf754d000b0b00ce65ea5bc6b655591"


def first_reachable_layer(target, coins, limit):
    """Bit k represents an amount reachable using exactly the current number of coins."""
    ceiling = (1 << (target + 1)) - 1
    current = 1
    for count in range(1, limit + 1):
        following = 0
        for coin in coins:
            following |= current << coin
        current = following & ceiling
        if current.bit_length() == target + 1:
            return count
    raise AssertionError("constructive bound does not reach target")


class LoopCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = cases()

    def test_six_crossed_inventories_and_independent_answers(self):
        expected = {"small": (217956, 2053, 1799, 79, 31, 257, (110, 110, 108)),
                    "large": (1004417, 5003, 4608, 163, 41, 768, (203, 204, 201))}
        for scale, (target, largest, other, x, y, modulus, answers) in expected.items():
            for shape, answer in zip(("dense", "modular", "cluster"), answers, strict=True):
                with self.subTest(scale=scale, shape=shape):
                    case = self.panel[f"loop-{scale}-{shape}"]
                    amount, count, *coins = map(int, case["stdin"].split())
                    self.assertEqual((amount, count, len(coins), coins[-1]), (target, 6, 6, largest))
                    self.assertEqual(coins, sorted(set(coins)))
                    self.assertEqual(gcd(*coins), 1)
                    self.assertIn(other, coins)
                    self.assertEqual(target, x * largest + y * other)
                    if shape == "modular":
                        self.assertEqual(gcd(*coins[:-1]), modulus)
                    if shape == "cluster":
                        self.assertGreater(coins[0], largest * 0.85)
                    if shape == "dense":
                        self.assertEqual(gcd(*coins[:2]), 1)
                        self.assertLess(coins[0], largest // 100)
                    self.assertEqual(first_reachable_layer(target, coins, x + y), answer)
                    self.assertEqual(case["expected_stdout"], f"{answer}\n")

    def test_registration_and_no_overlap(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            export(root)
            manifest = json.loads((root / "corpus.json").read_bytes())["cases"]
            self.assertEqual(Counter(r["split"] for r in manifest), {"history": 26, "fresh": 18})
            self.assertEqual(len({r["case"] for r in manifest}), 17)
            self.assertEqual(len({(r["case"], r["solver"]) for r in manifest}), 44)
            old_hashes = {r["input_sha256"] for r in manifest if r["split"] == "history"}
            new_hashes = {r["input_sha256"] for r in manifest if r["split"] == "fresh"}
            self.assertEqual((len(old_hashes), len(new_hashes)), (11, 6))
            self.assertTrue(old_hashes.isdisjoint(new_hashes))
            for row in manifest:
                data = (root / "inputs" / row["case"]).read_bytes()
                case = self.panel[row["case"]]
                self.assertEqual(data, case["stdin"].encode())
                self.assertEqual(sha256(data).hexdigest(), row["input_sha256"])
                self.assertEqual(sha256(case["expected_stdout"].encode()).hexdigest(), row["stdout_sha256"])
                self.assertEqual("amount_iterations" in row, row["solver"] == "bundles")

    @unittest.skipUnless(os.environ.get("DURANTE_LOOP_COIN_PAYLOAD"), "set DURANTE_LOOP_COIN_PAYLOAD to #165 archive")
    def test_all_44_sealed_executions(self):
        path = Path(os.environ["DURANTE_LOOP_COIN_PAYLOAD"])
        reg = json.loads((HERE.parent / "contest_coin_transfer/registration.json").read_bytes())
        with path.open("rb") as stream:
            self.assertEqual(file_digest(stream, "sha256").hexdigest(), PAYLOAD_SHA256)
        with tarfile.open(path) as source:
            for solver in SOLVERS:
                member = "bin/" + solver
                data = source.extractfile(member).read()
                expected = next(r["sha256"] for r in reg["files"] if r["file"] == member)
                self.assertEqual(sha256(data).hexdigest(), expected)
                with os.fdopen(os.memfd_create(solver), "wb") as binary:
                    binary.write(data)
                    binary.flush()
                    fd = binary.fileno()
                    for name, case in self.panel.items():
                        if solver in case["solvers"]:
                            with self.subTest(case=name, solver=solver):
                                result = subprocess.run([f"/proc/self/fd/{fd}"], pass_fds=(fd,), check=True,
                                                        input=case["stdin"].encode(), capture_output=True, timeout=20)
                                self.assertEqual(result.stdout, case["expected_stdout"].encode())


if __name__ == "__main__":
    unittest.main()
