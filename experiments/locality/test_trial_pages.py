"""One frozen estimate meets different deadlines on identical worker packets."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_pages as study, worker_page_policy
from collect import Invalid


class TrialPages(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.score()

    def test_same_solver_and_deadline_disagree(self):
        self.assertEqual(self.report["authority"], "diagnostic_only")
        self.assertEqual(self.report["receipts"], 4608)
        change = self.report["comparison"]
        self.assertEqual((change["shared"], len(change["changed"])), (354, 8))
        self.assertEqual({(c["default"], c["small"]) for c in change["changed"]},
                         {(study.limits.votes.AC, study.limits.votes.TLE)})
        name = "colors/rust-histogram/4096/dispersed"
        self.assertIn((name, 8), [(c["case"], c["limit_ms"]) for c in change["changed"]])
        self.assertEqual(change["incompatible_130"][name], [0, 2])
        self.assertEqual(len(change["incompatible_130"]), 17)
        self.assertEqual(len(change["flipped"]), 2)
        self.assertFalse(any(pair["clear"] for pair in change["flipped"]))
        times = self.report["worker_ns_x2"]
        for a, b in zip(times["default"][name], times["small"][name], strict=True):
            self.assertLess(a, 16_000_000)
            self.assertGreater(b, 16_000_000)

    def test_keep_both_policy_scores_separate(self):
        for mode, n, correct, missed, orders, right in (
                ("default", 370, 359, 7, 16, 15), ("small", 363, 352, 10, 19, 19)):
            summary = self.report["policies"][mode]
            self.assertEqual(summary["completed"], 48)
            order = summary["agreed_125"]
            self.assertEqual((order["n"], order["plus"]["both"]), (orders, right))
            for cpu in study.trial.CPUS:
                result = summary["decisions"][f"plus_projected_cpu{cpu}"]
                self.assertEqual((result["n"], result["correct"], result["missed_timeouts"],
                                  result["false_timeouts"]), (n, correct, missed, n - correct - missed))

    def test_exact_margin_and_intersection_endpoints(self):
        votes = dict(default={}, small={})
        specs = [dict(case="x"), dict(case="y")]
        clocks = dict(default=dict(x=[100, 100], y=[125, 125]),
                      small=dict(x=[169, 170], y=[120, 120]))
        result = study.contrast(specs, votes, clocks)
        self.assertEqual(result["incompatible_130"], {"x": [2]})
        self.assertEqual(result["flipped"], [dict(left="x", right="y", clear=True)])
        self.assertEqual(study.direction([1, 1], [1, 2]), 0)
        self.assertEqual(study.direction([1, 3], [2, 2]), 0)
        self.assertEqual(study.direction([4, 5], [5, 6], clear=True), 0)

    def test_backing_is_observed_in_a_separate_mapping(self):
        report = self.report["backing"]
        self.assertEqual(report["launches"], 216)
        for cpu in study.trial.CPUS:
            for advice, huge, faults in (("default", 16384, 8), ("nohugepage", 0, 2591),
                                         ("hugepage", 16384, 8)):
                row = report["medians"][f"cpu{cpu}/4096/dispersed/{advice}"]
                self.assertEqual(row["huge_kib"], [huge] * 6)
                self.assertEqual((row["write"]["minor"], row["write"]["major"]), (faults, 0))

    def test_require_matching_policy_cpu_and_fresh_receipts(self):
        with self.assertRaises(ValueError):
            worker_page_policy.configure("unknown")
        record = study.revision.read(study.model.HERE / "page-small-cpu0.json.gz")
        for change in (dict(policy="default"), dict(disabled=True), dict(cpu=2), dict(host="other")):
            with self.assertRaisesRegex(Invalid, "unexpected process policy"):
                study.validate(dict(record, policy=dict(record["policy"], **change)), "small", 0, [])
        with patch.object(study.revision, "read", return_value=record):
            with self.assertRaisesRegex(Invalid, "different page policy"):
                study.read("default", 0, [])
        run = record["run"]
        reused = run["rows"][0]["trials"][0]["receipt"]["sse_sha256"]
        with patch.object(study.limits, "vote_cells", return_value={}):
            with self.assertRaisesRegex(Invalid, "reused receipt"):
                study.agreed([run], [], {reused})
