"""Keep the follow-up readings separate from the historical worker study."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import trial_recheck as study
from collect import Invalid


class Recheck(TestCase):
    def test_rerun_uses_the_first_reading_and_a_four_run_native_median(self):
        result = study.score()
        self.assertTrue(result["selected_after_measurement"])
        self.assertEqual(result["cpus"], (1, 3))
        self.assertEqual((result["within130"], result["clear"], result["correct"]), (9, 7, 7))
        by_case = {r["case"]: r for r in result["cases"]}
        self.assertEqual(len(by_case), 20)
        wide = by_case["prefixes/rust-trie/262144/wide"]
        narrow = by_case["prefixes/rust-trie/262144/narrow"]
        self.assertEqual(wide["median_native_ns"], [136_092_500, 123_714_500])
        self.assertGreater(wide["factor"], 6)
        self.assertTrue(by_case["prefixes/rust-sorted/262144/wide"]["within130"])
        for i in (0, 1):
            self.assertGreater(wide["median_native_ns"][i], 6 * narrow["median_native_ns"][i])
            self.assertLess(wide["projected_ns"][i], narrow["projected_ns"][i])
        source = study.read()["runs"][0]["rows"]
        index = next(i for i, spec in enumerate(study.selected()) if spec["case"] == wide["case"])
        first = next(row["receipt"]["result"] for row in source if row["index"] == index and row["metered"])
        estimate = study.model.predict(first, study.model.read_model())["worker_projection"]
        self.assertEqual(wide["projected_ns"][0], estimate["estimated_cpu_ns"])

    def test_full_recheck_includes_all_new_cases_without_selecting_outliers(self):
        with patch.object(study, "selected", side_effect=AssertionError("selecting outliers")):
            result = study.score(prospective=True)
        self.assertFalse(result["selected_after_measurement"])
        self.assertEqual(result["cpus"], (1, 3))
        self.assertEqual((result["within130"], result["clear"], result["correct"]), (60, 10, 10))
        cases = result["cases"]
        specs = study.trial_v15r1.packets("prospective")
        self.assertEqual([r["case"] for r in cases], [s["case"] for s in specs])
        self.assertEqual(len(cases), 72)
        worst = max(cases, key=lambda r: r["factor"])
        self.assertEqual(worst["case"], "districts/rust-kosaraju/65536/global")
        self.assertEqual(worst["median_native_ns"], [31_320_500, 31_911_000])
        self.assertEqual(worst["projected_ns"], [13_105_691, 13_106_578])
        self.assertTrue(all(r["within130"] for r in cases if r["case"].endswith("/65536/grid")))
        other = study.read()
        with patch.object(study.revision, "read", return_value=other), self.assertRaisesRegex(Invalid, "archive"):
            study.read(prospective=True)

    def test_wrong_cpu_substituted_requests_and_reused_responses_are_rejected(self):
        data, specs = study.read(), study.selected()
        for kind in ("cpu", "order", "native", "metered", "duplicate"):
            invalid = deepcopy(data)
            run = invalid["runs"][0]
            rows = run["rows"]
            if kind == "cpu":
                run["meta"]["cpu"] = 0
            elif kind == "order":
                rows[0], rows[1] = rows[1], rows[0]
            elif kind == "duplicate":
                invalid["runs"][1]["rows"][0]["receipt"]["sse_sha256"] = rows[0]["receipt"]["sse_sha256"]
            else:
                first = next(r for r in rows if r["metered"] == (kind == "metered"))
                first["receipt"]["request_sha256"] = "0" * 64
            with self.subTest(kind=kind), self.assertRaises(Invalid):
                study.readings(invalid, specs)
        with patch.object(study.revision, "read", return_value=invalid), self.assertRaisesRegex(Invalid, "archive"):
            study.read()
