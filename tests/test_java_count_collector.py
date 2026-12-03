import json
from pathlib import Path
import subprocess
import sys
import unittest

STUDY = Path(__file__).resolve().parents[1] / "experiments/java_timing"
sys.path.insert(0, str(STUDY))
import parity


class CountCollector(unittest.TestCase):
    def setUp(self):
        self.archive = json.loads((STUDY / "evidence/count-parity.json").read_bytes())

    def test_historical_cells_reproduce_recorded_comparisons(self):
        a = self.archive
        self.assertEqual(parity.compare(a["cells"]),
                         (a["compared"], a["differences"], a["maps_dependent_differences"]))
        main = a["cells"]["main"]
        self.assertEqual(parity.compare({"first": main, "second": main}), (63, [], []))

    def test_empty_or_missing_common_cell(self):
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            parity.compare({"a": {}, "b": {}})
        for cells in self.archive["cells"].values():
            del cells["lcs/cpp-dyn/latency"]
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            parity.compare(self.archive["cells"])

    def test_invalid_completed_and_stopped_rows_even_if_shared(self):
        rows = self.archive["cells"]["main"]
        for cell, key, value in (("fenwick/rust/durante", "instructions", None),
                                 ("kmp/rust/budget-half", "complete", True),
                                 ("lcs/cpp-static/budget-half", "rep_bytes", 0)):
            with self.subTest(cell=cell):
                mutated = dict(rows)
                mutated[cell] = dict(rows[cell], **{key: value})
                with self.assertRaises(ValueError):
                    parity.compare({"first": mutated, "second": mutated})

    def test_native_control_coverage_and_duplicate_measured_row(self):
        result = {"schema": 1, "build_failures": [], "settings": {"repeat": 1, "no_aslr": True},
                  "rows": []}
        with self.assertRaisesRegex(ValueError, "native controls"):
            parity.counts_by_cell(result)
        row = {"problem": "lcs", "lang": "rust", "mode": "durante", "errors": []}
        result["rows"] = [row, row]
        with self.assertRaisesRegex(ValueError, "duplicate measured"):
            parity.counts_by_cell(result)

    def test_collection_reconstructs_every_archived_measured_row(self):
        expected = self.archive["cells"]["main"]
        rows = [{"problem": problem, "lang": lang, "mode": "native", "errors": [],
                 "exit": 0, "output_ok": True}
                for problem in parity.problems.PROBLEMS for lang in parity.LANGS]
        for cell, measurement in expected.items():
            problem, lang, mode = cell.split("/")
            data = dict(measurement)
            errors = data.pop("errors")
            rows.append({"problem": problem, "lang": lang, "mode": mode,
                         "errors": errors, "report": {"measurement": data}})
        result = {"schema": 1, "build_failures": [], "settings": {"repeat": 1, "no_aslr": True},
                  "rows": rows}
        self.assertEqual(parity.counts_by_cell(result), expected)
        result["rows"].append(rows[0])
        with self.assertRaisesRegex(ValueError, "duplicate or failed native"):
            parity.counts_by_cell(result)

    def test_invalid_schedule_rejected_before_inspecting_binaries(self):
        base = [sys.executable, "-B", str(STUDY / "parity.py"), "--output", "unused",
                "--runner-bin", "unused", "--config", "first=unused,unused"]
        for extra, message in (([], "at least two"), (["--config", "first=x,y"], "repeated configuration")):
            result = subprocess.run(base + extra, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
