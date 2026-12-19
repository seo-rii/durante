"""Validate the workspace-length study against the original worker receipts."""
from copy import deepcopy
from math import log
from statistics import median
from unittest import TestCase

from . import workspace_paths as study
from . import default_model as model, limit_stability, revision, worker_replay


class WorkspacePaths(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(study.ARCHIVE)

    def test_selection_uses_prior_runs_and_distinct_matched_controls(self):
        groups = [revision.read(p) for p in (worker_replay.ARCHIVE, *worker_replay.REPEATS)]
        limits = worker_replay.score(*groups)["deadlines"]["worker_repeats"]["unanimous_predictions"]
        times = {p["case"]: p["estimates_ns"] for p in limits}
        specs = limit_stability.references() + limit_stability.references(additional=True)
        noisy = [i for i, spec in enumerate(specs)
                 if (ns := times.get(spec["case"])) and 100 * (max(ns) - min(ns)) > ns[0]]
        self.assertEqual(noisy, study.INDICES[::2])
        used = set(noisy)
        for index, control in zip(noisy, study.INDICES[1::2], strict=True):
            anchor = specs[index]

            def distance(j):
                return (specs[j]["binary_sha256"] != anchor["binary_sha256"],
                        abs(log(median(times[specs[j]["case"]]) / median(times[anchor["case"]]))), j)

            available = [j for j, r in enumerate(specs) if j not in used and r["case"] in times
                         and r["language"] == anchor["language"]]
            self.assertEqual(control, min(available, key=distance))
            used.add(control)

    def test_spread_and_instruction_deltas_at_fixed_width(self):
        self.assertEqual(model.fingerprint(self.data),
                         "881de8785abfd3b94491a243ed04d5c5bc12005d98c5e245dc5293ffcbbb8037")
        result = study.score(self.data)
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual(result["launches"], 768)
        self.assertEqual([c["launches"] for c in result["cases"]], [64] * 12)
        self.assertEqual(result["max_pct"], 7.77147)
        self.assertEqual(result["same_width_max_pct"], 0.20246)
        self.assertEqual([c["instructions_36_minus_34"] for c in result["cases"][::2]],
                         [623, -1785, 3261, -1270150, 14, 7])

    def test_ambiguous_or_invalid_suffix_lengths_are_rejected(self):
        self.assertEqual(study.run_width("/work/worker", [[10, 9]]), 36)
        self.assertEqual(study.run_width("/work/work", [[10, 10]]), 34)
        for digits in ([], [[9, 10], [10, 9]], [[10]], [[True, 9]], [[10, 0]], [[11, 10]]):
            with self.subTest(digits=digits), self.assertRaises(ValueError):
                study.run_width("/work/worker", digits)

    def test_reject_mixed_schedules_and_duplicate_receipts(self):
        data = deepcopy(self.data)
        rows = data["/work/worker"]["rows"]
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "requests or order"):
            study.score(data)
        rows[0], rows[1] = rows[1], rows[0]
        row = next(r for r in rows if r["turn"] == 1 and r["pos"] == rows[0]["pos"])
        row["receipt"] = rows[0]["receipt"]
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            study.score(data)

    def test_reject_wrong_root_and_trial_metadata(self):
        data = deepcopy(self.data)
        short = data.pop("/work/work")
        data["/work/worker2"] = short
        with self.assertRaisesRegex(ValueError, "workspace schedule"):
            study.score(data)
        data = deepcopy(self.data)
        data["/work/worker"]["rows"][0]["turn"] = False
        with self.assertRaisesRegex(ValueError, "invalid turn"):
            study.score(data)
