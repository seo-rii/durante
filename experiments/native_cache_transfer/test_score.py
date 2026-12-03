"""Test completion, pilot-only fitting, held-out families and exact certificate replay."""

from copy import deepcopy
import unittest

import score


def fixture():
    refs, records = {}, {}
    for cohort, count in score.COHORTS.items():
        for i in range(count):
            name = f"{cohort}/{i:02}"
            e = dict(Ir=800+17*i, D1mr=i % 7, D1mw=i**2 % 17, DLmr=i % 3, DLmw=i**3 % 5,
                     Bcm=i % 11, Bim=i*i % 13, Dr=200+i, Dw=75+i, Bc=12+i, Bi=3+i % 3)
            target = sum(a*b for a,b in zip(score.features(e), (10, 17, 240, 29, 1500)))
            refs[name] = dict(problem=f"algorithm-{i%4}", ordinary_ns=[target]*7, request_sha256=name,
                              input_sha256=name+"/stdin", expected_sha256=name+"/stdout", artifact_digests={"Main":"bin"})
            records[name] = dict(status="complete", events=e, tool_cpu_ns=2*target, tool_wall_ns=3*target,
                                 request_sha256=name, stdin_sha256=name+"/stdin", stdout_sha256=name+"/stdout",
                                 artifact_sha256="bin")
    return refs, records


class ScoringTest(unittest.TestCase):
    def test_certificate_and_heldout_families(self):
        refs, records = fixture()
        result = score.score(refs, records)
        self.assertEqual(result["primary"]["passed"], 92)
        self.assertTrue(result["passes_heldout_80"])
        self.assertEqual(result, score.score(refs, records, result))
        self.assertTrue(all(n.startswith("pilot/") for n in result["primary"]["training"]))
        for family, fold in result["family_holdout"].items():
            self.assertTrue(all(refs[n]["problem"] != family for n in fold["training"]))
            self.assertTrue(all(refs[n]["problem"] == family for n in fold["cases"]))
        self.assertEqual(result["overhead"]["tool_cpu_ns"]["median_over_reference"], 2)

    def test_incomplete_pilot_and_missing_events(self):
        refs, records = fixture()
        records["pilot/00"]["status"] = "timeout"
        result = score.score(refs, records)
        self.assertFalse(result["passes_heldout_80"])
        self.assertEqual(result["primary"]["missing_training"], ["pilot/00"])
        self.assertEqual(result["primary"]["passed"], 0)
        self.assertEqual(result["statuses"], {"complete":91, "timeout":1})
        for name in ("mixed/00", "short/01"):
            bad = deepcopy(records)
            del bad[name]["events"]["Bim"]
            with self.assertRaisesRegex(ValueError, "event"):
                score.score(refs, bad)
        records["mixed/00"]["stdout_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "stdout"):
            score.score(refs, records)


if __name__ == "__main__":
    unittest.main()
