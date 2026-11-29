import importlib.util
import json
from pathlib import Path
import unittest

STUDY = Path(__file__).resolve().parents[1] / "experiments/java_timing"
spec = importlib.util.spec_from_file_location("verify_counts", STUDY / "verify_counts.py")
counts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(counts)


class ArchivedContestCounts(unittest.TestCase):
    def setUp(self):
        self.evidence = json.loads((STUDY / "evidence/count-parity.json").read_bytes())
        self.timing = json.loads((STUDY / "results.json").read_bytes())

    def test_full_historical_panel(self):
        self.assertEqual(counts.verify(self.evidence, self.timing), {
            "completed_comparisons": {"cpp-static": 63, "cpp-dyn": 63, "rust": 63},
            "stopped_state_comparisons": 63,
            "rust_instruction_delta_range": [-5169, 216],
            "rust_differences": {"instructions": 42, "rep_bytes": 0, "rep_entries": 0},
        })

    def test_missing_cell_in_every_arm(self):
        for cells in self.evidence["cells"].values():
            del cells["dijkstra/cpp-static/latency"]
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            counts.verify(self.evidence, self.timing)

    def test_changed_dynamic_cpp_rep_count(self):
        self.evidence["cells"]["client"]["lcs/cpp-dyn/durante"]["rep_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "C[+][+] counters differ"):
            counts.verify(self.evidence, self.timing)

    def test_early_stop_with_fabricated_complete_counter(self):
        self.evidence["cells"]["both"]["kmp/rust/budget-half"]["instructions"] = 0
        with self.assertRaisesRegex(ValueError, "stopped measurement"):
            counts.verify(self.evidence, self.timing)

    def test_missing_rust_difference(self):
        self.evidence["maps_dependent_differences"].pop()
        with self.assertRaisesRegex(ValueError, "Rust differences"):
            counts.verify(self.evidence, self.timing)

    def test_configuration_substitution(self):
        self.evidence["configs"]["both"] = self.evidence["configs"]["main"]
        with self.assertRaisesRegex(ValueError, "identity"):
            counts.verify(self.evidence, self.timing)


if __name__ == "__main__":
    unittest.main()
