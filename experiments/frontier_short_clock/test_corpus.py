from collections import deque
from hashlib import sha256
import json
from math import gcd
from pathlib import Path
import tempfile
import unittest

from experiments.frontier_short_clock import corpus


def frontier(target, denominations):
    visited = bytearray(target + 1)
    visited[0] = 1
    queue = deque([0])
    depth, candidates = 0, 0
    while queue:
        for _ in range(len(queue)):
            current = queue.popleft()
            if current == target:
                return depth, candidates
            candidates += len(denominations)
            for coin in denominations:
                value = current + coin
                if value <= target and not visited[value]:
                    visited[value] = 1
                    queue.append(value)
        depth += 1
    return -1, candidates


class FrontierCorpus(unittest.TestCase):
    def test_crossed_inputs_and_optima(self):
        actual = corpus.cases()
        self.assertEqual((len(actual), len({r["input_sha256"] for r in actual})), (16, 16))
        for r in actual:
            t, n, *coins = map(int, r["stdin"].split())
            self.assertEqual((n, len(set(coins)), t), (6, 6, r["target"]))
            self.assertEqual(t % r["scale"], 0)
            self.assertTrue(all(c % r["scale"] == 0 for c in coins))
        for family, denomin in corpus.HELD_OUT.items():
            original = frontier(corpus.BASE_TARGET, denomin)
            cells = [r for r in actual if r["split"] == "holdout" and r["family"] == family]
            self.assertEqual([r["scale"] for r in cells], list(corpus.SCALES))
            for r in cells:
                t, _, *coins = map(int, r["stdin"].split())
                self.assertEqual([c // r["scale"] for c in coins], list(denomin))
                self.assertEqual(t // r["scale"], corpus.BASE_TARGET)
                self.assertEqual(r["expected_stdout"], f"{original[0]}\n")
        for r in actual[:4]:
            t, _, *coins = map(int, r["stdin"].split())
            factor = gcd(t, *coins)
            d, _ = frontier(t // factor, tuple(c // factor for c in coins))
            self.assertEqual(r["expected_stdout"], f"{d}\n")

    def test_raw_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            corpus.export(folder)
            manifest = json.loads((folder / "corpus.json").read_bytes())["cases"]
            self.assertEqual(len(manifest), 16)
            rows = {r["case"]: r for r in corpus.cases()}
            for r in manifest:
                raw = (folder / "inputs" / r["case"]).read_bytes()
                self.assertEqual((r["solver"], r["problem"]), ("frontier", "3610093"))
                self.assertEqual(sha256(raw).hexdigest(), r["input_sha256"])
                self.assertEqual(raw.decode(), rows[r["case"]]["stdin"])
                self.assertEqual(sha256(rows[r["case"]]["expected_stdout"].encode()).hexdigest(), r["stdout_sha256"])
