"""Check input coverage, exact outputs, byte identities and source-level scan counts."""
import hashlib
import json
from math import gcd
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

from corpus import HERE, SOLVERS, cases, export

# The original #230 public-judge overlay also contains the two #161 contest-study ELFs.
OVERLAY = "e27de17d0345a08e26202f5a284edd8b01cb2b47efb017a1d88bf85c89d2224d"
BINARIES = {
    "bundles": "2cf1597ad21c7855d1c990f821b5e12e138e4edb5e2fed2544094b41b6555c20",
    "residue": "cce5b02b3bc7c1eb0364b5423e8331d76ae9a460704f55bb2b62bd91a65ebb9b",
    "frontier": "24db172a314ab5eca56f2a5251cd44314ec805fd4f51b170fe7d9f0a48753ede",
}


class CoinTransferCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = cases()

    def test_matched_targets_and_feasible_oracles(self):
        expected = {"coins-stepped": (350513, 88), "coins-upper-band": (350513, 86),
                    "coins-mixed": (1150789, 286), "coins-modular": (1150789, 288)}
        self.assertEqual(set(self.panel), set(expected))
        for key, (target, answer) in expected.items():
            with self.subTest(case=key):
                row = self.panel[key]
                actual_target, count, *coins = map(int, row["stdin"].split())
                self.assertEqual((actual_target, count, len(set(coins)), max(coins)), (target, 6, 6, 4093))
                self.assertEqual(gcd(*coins), 1)
                self.assertEqual(coins, sorted(coins))
                self.assertGreater(min(coins), 1)
                self.assertEqual(row["expected_stdout"], f"{answer}\n")
                self.assertEqual(row["solvers"], list(SOLVERS))
                x, y = (69, 19) if target == 350513 else (233, 55)
                self.assertIn(3584, coins)
                self.assertEqual(x * max(coins) + y * 3584, target)
                self.assertLessEqual((target + max(coins) - 1) // max(coins), answer)
                self.assertLessEqual(answer, x + y)
        modular = list(map(int, self.panel["coins-modular"]["stdin"].split()))[2:]
        self.assertEqual(gcd(*modular[:-1]), 512)

    def test_manifest_names_freshness_and_solver_counters(self):
        earlier = set()
        for study in ("contest_size_clock", "contest_shape_clock"):
            registered = json.loads((HERE.parent / study / "registration.json").read_bytes())
            earlier.update(row["input_sha256"] for row in registered["cases"])
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            export(directory)
            manifest = json.loads((directory / "corpus.json").read_bytes())["cases"]
            self.assertEqual(len(manifest), 12)
            self.assertEqual({(r["case"], r["solver"]) for r in manifest},
                             {(k, s) for k in self.panel for s in SOLVERS})
            hashes = {r["input_sha256"] for r in manifest}
            self.assertEqual(len(hashes), 4)
            self.assertTrue(hashes.isdisjoint(earlier))
            for row in manifest:
                case = self.panel[row["case"]]
                data = (directory / "inputs" / row["case"]).read_bytes()
                self.assertEqual(data, case["stdin"].encode())
                self.assertEqual(row["input_sha256"], hashlib.sha256(data).hexdigest())
                self.assertEqual(row["stdout_sha256"], hashlib.sha256(case["expected_stdout"].encode()).hexdigest())
                if row["solver"] == "bundles":
                    target, _, *coins = map(int, data.split())
                    visits = 0
                    for coin in coins:
                        remaining = target // coin
                        size = 1
                        while remaining:
                            count = min(remaining, size)
                            visits += target - count * coin + 1
                            remaining -= count
                            size *= 2
                    self.assertEqual(row["amount_iterations"], visits)
                else:
                    self.assertNotIn("amount_iterations", row)

    @unittest.skipUnless(os.environ.get("DURANTE_COIN_TRANSFER_OVERLAY"), "set DURANTE_COIN_TRANSFER_OVERLAY to #230")
    def test_original_submissions_on_all_inputs(self):
        archive = Path(os.environ["DURANTE_COIN_TRANSFER_OVERLAY"])
        with archive.open("rb") as stream:
            self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), OVERLAY)
        with tarfile.open(archive) as source:
            for solver in SOLVERS:
                data = source.extractfile("bin/" + solver).read()
                self.assertEqual(hashlib.sha256(data).hexdigest(), BINARIES[solver])
                with os.fdopen(os.memfd_create(solver), "wb") as binary:
                    binary.write(data)
                    binary.flush()
                    fd = binary.fileno()
                    for name, case in self.panel.items():
                        with self.subTest(solver=solver, case=name):
                            result = subprocess.run([f"/proc/self/fd/{fd}"], pass_fds=(fd,),
                                                    input=case["stdin"].encode(), capture_output=True,
                                                    check=True, timeout=20)
                            self.assertEqual(result.stdout, case["expected_stdout"].encode())


if __name__ == "__main__":
    unittest.main()
