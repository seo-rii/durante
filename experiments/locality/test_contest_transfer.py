"""Check native registrations and two-boot comparisons without running solvers."""
from collections import Counter
from unittest import TestCase, mock

from experiments.locality import contest_transfer as study


class Registrations(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_direct_cpu_samples_and_distinct_solver_inputs(self):
        rows = self.rows
        self.assertEqual(study.model.fingerprint(rows), study.REFERENCE)
        self.assertEqual(Counter(r["solver"] for r in rows), dict(scrivener=31, scrivener_lifting=31, wall=12))
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in rows}), 74)
        self.assertEqual(len({r["case"] for r in rows}), 74)
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 3)
        for row in rows:
            for key in ("gce_samples_ns", "peer_samples_ns"):
                self.assertEqual(len(row[key]), 9)
                self.assertTrue(all(type(ns) is int and ns > 0 and ns % 1000 == 0 for ns in row[key]))

    def test_first_registration_per_input_not_per_name(self):
        inputs = {solver: {r["input_sha256"] for r in self.rows if r["solver"] == solver} for solver in study.SOURCES}
        self.assertEqual(inputs["scrivener"], inputs["scrivener_lifting"])
        self.assertNotIn(study.EXCLUDED, inputs["scrivener"])
        self.assertEqual(Counter(r["panel"] for r in self.rows),
                         dict(scrivener_order=6, scrivener_cache=6, scrivener_pages=10, scrivener_streams=12,
                              scrivener_lazy=12, scrivener_rank=16, contest_branch=5, wall_locality=7))
        ascending = [r for r in self.rows if r["pattern"] == "ascending"]
        self.assertEqual({r["panel"] for r in ascending}, {"scrivener_order", "contest_branch", "wall_locality"})
        self.assertEqual(len({r["input_sha256"] for r in ascending}), 3)

    def test_reused_boot_is_rejected_before_joining_samples(self):
        with mock.patch.object(study, "native", return_value=("same-boot", {})), self.assertRaisesRegex(
                ValueError, "boot"):
            study.references()


def sample(solver, first, second):
    wall = solver == "wall"
    return dict(solver=solver, problem="wall" if wall else "scrivener", input_sha256="b" if wall else "a",
                gce_samples_ns=[first] * 9, peer_samples_ns=[second] * 9)


class Comparisons(TestCase):
    def test_tolerances_are_inclusive_and_required_on_each_boot(self):
        # 120 is exactly 20% high on one boot and 20% low on its peer.
        # The Wall estimate passes 30% on the first but misses on the peer.
        rows = [sample("scrivener", 100, 150), sample("scrivener_lifting", 200, 200), sample("wall", 100, 190)]
        result = study.comparisons(rows, [120, 260, 130])
        self.assertEqual(result["all"], dict(n=3, both_within_20pct=1, both_within_30pct=2))
        self.assertEqual(result["known_solvers"], dict(n=2, both_within_20pct=1, both_within_30pct=1))
        self.assertEqual(result["new_solver"], dict(n=1, both_within_20pct=0, both_within_30pct=1))
        self.assertEqual(result["order"], dict(pairs=1, primary_correct=1, repeat_correct=1, stable=1,
                                               stable_correct=1, predicted_ties=0))

    def test_a_native_reversal_is_not_a_stable_implementation_order(self):
        rows = [sample("scrivener", 100, 200), sample("scrivener_lifting", 200, 100)]
        result = study.comparisons(rows, [100, 200])
        self.assertEqual(result["order"], dict(pairs=1, primary_correct=1, repeat_correct=0, stable=0,
                                               stable_correct=0, predicted_ties=0))
        with self.assertRaises(ValueError):
            study.comparisons(rows, [100])
