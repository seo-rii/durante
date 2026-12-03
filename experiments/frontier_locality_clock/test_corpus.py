from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from experiments.frontier_locality_clock import corpus, prepare
from experiments.frontier_short_clock.test_corpus import frontier


class MatchedInventories(unittest.TestCase):
    def test_fresh_held_out_grid_and_independent_answers(self):
        cases = corpus.cases()
        self.assertEqual(len(cases), 18)
        old = set()
        for name in ("frontier_short_clock", "frontier_fill_clock", "contest_loop_clock"):
            reg = Path(corpus.__file__).resolve().parents[1] / name / "registration.json"
            old.update(r["input_sha256"] for r in json.loads(reg.read_bytes())["cases"])
        hashes = {r["input_sha256"] for r in cases}
        self.assertEqual(len(hashes), len(cases))
        self.assertTrue(hashes.isdisjoint(old))
        for family, coins in corpus.FAMILIES.items():
            answer, candidates = frontier(corpus.TARGET, coins)
            if family.endswith("-reachable"):
                self.assertGreater(answer, 0)
            else:
                self.assertEqual(answer, -1)
                self.assertEqual(candidates, 6 * (corpus.TARGET // 2 + 1))
            members = [r for r in cases if r["family"] == family]
            self.assertEqual([r["scale"] for r in members], list(corpus.SCALES))
            for r in members:
                target, count, *values = map(int, r["stdin"].split())
                self.assertEqual(r["split"], "holdout")
                self.assertEqual((target, count, len(set(values))), (corpus.TARGET * r["scale"], 6, 6))
                self.assertEqual(values, [c * r["scale"] for c in coins])
                self.assertEqual(r["expected_stdout"], f"{answer}\n")
                self.assertEqual(sha256(r["stdin"].encode()).hexdigest(), r["input_sha256"])
                self.assertEqual(sha256(r["expected_stdout"].encode()).hexdigest(), r["stdout_sha256"])
        for interval in ("narrow", "wide"):
            a, b = [corpus.FAMILIES[f"{interval}-{direction}"] for direction in ("forward", "reverse")]
            self.assertEqual(a, b[::-1])
            self.assertTrue(all(c % 2 == 0 for c in a))
            self.assertIn(2, a)

    def test_guest_order_and_exported_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            corpus.export(directory)
            registered = json.loads((directory / "corpus.json").read_bytes())["cases"]
            order = prepare.schedule(registered)
            self.assertEqual(len(order), len(set(order)))
            self.assertEqual(len(order), 234)
            by_mode = Counter((name, mode) for name, _, _, mode, _ in order)
            for row in registered:
                self.assertEqual((row["solver"], row["problem"]), ("frontier", "3610093"))
                data = (directory / "inputs" / row["case"]).read_bytes()
                self.assertEqual(sha256(data).hexdigest(), row["input_sha256"])
                self.assertEqual([by_mode[row["case"], m] for m in ("native", "histogram", "locality")], [9, 2, 2])
            for start in range(0, len(order), 18):
                self.assertEqual(len({r[0] for r in order[start:start + 18]}), 18)
