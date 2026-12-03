"""Cross-check oracle identities, new inputs and every supplied executable's stdout."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from experiments.native_reference_clock import corpus

HERE = Path(__file__).resolve().parent
BINARIES = os.environ.get("DURANTE_NATIVE_REFERENCE_BIN")


class CorpusTest(unittest.TestCase):
    def test_registered_answers_and_distinct_inputs(self):
        rows = corpus.cases()
        self.assertEqual(Counter(row["problem"] for row in rows), {"3610093": 12, "range_min": 4, "shortest_paths": 4})
        self.assertEqual(len({(r["case"], r["solver"]) for r in rows}), 20)
        inputs = {r["input_sha256"] for r in rows}
        self.assertEqual(len(inputs), 8)
        for row in rows:
            self.assertEqual(row["input_sha256"], sha256(row["stdin"].encode()).hexdigest())
            self.assertEqual(row["stdout_sha256"], sha256(row["expected_stdout"].encode()).hexdigest())
        for study in ("coin_solver_clock", "residue_fallback_clock", "frontier_short_clock",
                      "frontier_fill_clock", "frontier_locality_clock", "contest_loop_clock"):
            registered = json.loads((HERE.parent / study / "registration.json").read_bytes())
            self.assertTrue(inputs.isdisjoint(row["input_sha256"] for row in registered["cases"]))
        self.assertEqual(corpus.reference_stdout(0), "37\n")
        state = 37
        for i in range(1, 130):
            state = (state * 6364136223846793005 + 1442695040888963407) % (1 << 64)
            self.assertEqual(corpus.reference_stdout(i), f"{state}\n")

    @unittest.skipUnless(BINARIES, "requires the registered binaries")
    def test_all_submitted_programs_and_reference(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            # The archive build folder can be on a noexec mount.
            for solver in {row["solver"] for row in corpus.cases()} | {"reference"}:
                shutil.copy2(Path(BINARIES) / solver, root / solver)
            for row in corpus.cases():
                with self.subTest(case=row["case"], solver=row["solver"]):
                    data = subprocess.check_output([root / row["solver"]], input=row["stdin"].encode(), timeout=10)
                    self.assertEqual(data, row["expected_stdout"].encode())
            self.assertEqual(subprocess.check_output([root / "reference"], input=b"", timeout=10),
                             corpus.reference_stdout().encode())


if __name__ == "__main__":
    unittest.main()
