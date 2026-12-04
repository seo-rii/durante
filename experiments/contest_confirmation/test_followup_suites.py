"""Verify suite coverage and catch mistakes in the analytical grid oracles."""

from collections import Counter, defaultdict
import json
from random import Random
import unittest

from followup_suites import (
    GRID_DIMENSIONS, GRID_LAYOUTS, HERE, MATRIX_SOLVERS, SUITES, grid_case, managed, native,
)


def read_cases(path):
    return json.loads(path.read_bytes())["cases"]


class FollowupRegistrationTest(unittest.TestCase):
    def test_manifest_sources_and_disjoint_inputs(self):
        input_hashes = set()
        case_ids = set()
        for path in (HERE / "manifest.json", HERE / "expanded-manifest.json",
                     native.HERE / "manifest.json", native.HERE / "mixed-manifest.json",
                     HERE.parent / "contest_hundred" / "manifest.json",
                     HERE.parent / "contest_hundred" / "validation-v2.json"):
            input_hashes.update(row["stdin_sha256"] for row in read_cases(path))
        for name in SUITES:
            for row in read_cases(HERE / f"{name}-manifest.json"):
                self.assertNotIn(row["case_id"], case_ids)
                self.assertNotIn(row["stdin_sha256"], input_hashes)
                self.assertEqual(native.digest((native.ROOT / row["source"]).read_bytes()), row["source_sha256"])
                self.assertGreater(row["stdin_bytes"], 0)
                self.assertLess(row["stdin_bytes"], 26 << 20)
                self.assertGreater(row["stdout_bytes"], 0)
                self.assertLessEqual(row["stdout_bytes"], 2 << 20)
                input_hashes.add(row["stdin_sha256"])
                case_ids.add(row["case_id"])

    def test_runtime_matrix_has_five_bands_for_each_new_solver(self):
        earlier = {row["source_sha256"] for row in read_cases(HERE / "expanded-manifest.json")}
        rows = read_cases(HERE / "runtime-matrix-manifest.json")
        self.assertEqual(Counter(r["language"] for r in rows), dict.fromkeys(MATRIX_SOLVERS, 15))
        cells = defaultdict(set)
        for row in rows:
            self.assertNotIn(row["source_sha256"], earlier)
            cells[row["language"], row["problem"]].add(row["variant"])
        self.assertEqual(set(cells), {(language, problem) for language, problems in MATRIX_SOLVERS.items()
                                      for problem in problems})
        self.assertTrue(all(bands == set(range(1, 6)) for bands in cells.values()))

    def test_native_suite_sweeps_both_inputs(self):
        rows = read_cases(HERE / "native-sensitivity-manifest.json")
        self.assertEqual(Counter(r["problem"] for r in rows), {"coins": 24, "grid": 24})
        for scale in range(1, len(GRID_DIMENSIONS) + 1):
            ids = {f"native-sensitivity-grid-{scale}-{layout}" for layout in GRID_LAYOUTS}
            self.assertTrue(ids <= {row["case_id"] for row in rows})

    def test_grid_oracles_match_generic_bfs(self):
        for height, width in ((7, 13), (9, 8), (18, 27)):
            for layout in GRID_LAYOUTS:
                with self.subTest(height=height, width=width, layout=layout):
                    data, answer = grid_case(Random(413), height, width, layout)
                    self.assertEqual(answer, managed.problems.ref_bfs_grid(data).encode())


if __name__ == "__main__":
    unittest.main()
