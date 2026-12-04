from collections import Counter
import unittest

from prepare import HERE, pretty, registration


class SupplementalRegistrationTest(unittest.TestCase):
    def test_all_six_languages_and_both_verdicts_have_one_case_each(self):
        cases = registration()["cases"]
        self.assertEqual(len(cases), 12)
        self.assertEqual(len({c["case_id"] for c in cases}), 12)
        self.assertEqual(set(Counter((c["language"], c["expected_status"]) for c in cases).values()), {1})
        self.assertEqual({c["language"] for c in cases}, {"CPP20", "RUST2024", "JAVA21", "ERLANG", "PYPY3", "JAVASCRIPT"})
        self.assertTrue(all(c["case_id"].startswith("verdict2-") for c in cases))

    def test_source_bytes_and_declared_modes_are_frozen(self):
        self.assertEqual((HERE / "registration.json").read_bytes(), pretty(registration()))
        for case in registration()["cases"]:
            expected_mode = "error\n" if case["expected_status"] == "Runtime Error" else "memory\n"
            self.assertEqual(case["stdin"], expected_mode)
            self.assertLessEqual(case["memory_mb"], 128)


if __name__ == "__main__":
    unittest.main()
