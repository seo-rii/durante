"""Recheck the signed work and threshold inequalities independently of prices."""
from unittest import TestCase, mock

from experiments.locality import limit_stability, margin_certificate as proof, revision


class DeadlineMargin(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = []
        for additional, path in ((False, limit_stability.ARCHIVE), (True, limit_stability.EXTRA_ARCHIVE)):
            reference = limit_stability.references(additional=additional)
            capture = revision.read(path)["captures"][0]
            cls.rows.extend(limit_stability.validate_run(capture, reference, True, additional=additional))

    def test_shared_prices_have_limited_separation(self):
        with mock.patch.object(proof.model, "estimate_ns", side_effect=AssertionError):
            bound = proof.verify(self.rows)
        self.assertEqual(bound, dict(n=528, features=22, timeout_terms=1, finish_terms=1,
                                     timeout_weighted_ms=36, finish_weighted_ms=39,
                                     impossible_margin_bps=400))

    def test_weaker_threshold_does_not_give_the_same_proof(self):
        with mock.patch.object(proof, "MARGIN_BPS", 399), self.assertRaisesRegex(ValueError, "insufficient"):
            proof.verify(self.rows)

    def test_wrong_weights_and_nonunanimous_or_unknown_witness(self):
        key = next(key for key, weight in proof.WEIGHTS.items() if weight > 0)
        # Change the weighted launch balance to +1.
        excess = proof.WEIGHTS[key] - sum(proof.WEIGHTS.values()) + 1
        for weight, message in ((-1, "wrong witness"), (True, "wrong witness"), (excess, "every term")):
            with self.subTest(weight=weight), mock.patch.dict(proof.WEIGHTS, {key: weight}):
                with self.assertRaisesRegex(ValueError, message):
                    proof.verify(self.rows)
        with mock.patch.dict(proof.WEIGHTS, {(key[0], 1): 42}), self.assertRaisesRegex(ValueError, "missing"):
            proof.verify(self.rows)

    def test_changed_nonwitness_limit_and_incomplete_cohort(self):
        row = self.rows[0]
        self.assertNotIn(row["case"], {case for case, _ in proof.WEIGHTS})
        limits = [dict(t, limit_ms=t["limit_ms"] + 100) for t in row["limits"]]
        with self.assertRaisesRegex(ValueError, "different margin panel"):
            proof.verify([dict(row, limits=limits), *self.rows[1:]])
        with self.assertRaisesRegex(ValueError, "different margin panel"):
            proof.verify([dict(row, instructions=row["instructions"] + 1), *self.rows[1:]])
        with self.assertRaisesRegex(ValueError, "incomplete deadline"):
            proof.verify(self.rows[1:])


class ReplayMargin(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = list(proof._runs())

    def check(self, runs):
        # Reuse the same validated captures for the mutation tests.
        with mock.patch.object(proof, "_runs", return_value=runs):
            return proof.verify_replays()

    def test_sixteen_runs_keep_one_set_of_native_labels(self):
        with mock.patch.object(proof.model, "estimate_ns", side_effect=AssertionError):
            result = self.check(self.runs)
        self.assertEqual(result, dict(n=528, runs=16, inequalities=8448, features=22,
                                      timeout_terms=7, finish_terms=3, timeout_weighted_ms=99_999_839,
                                      finish_weighted_ms=108_311_113, impossible_margin_bps=399))
        self.assertLess(result["impossible_margin_bps"], proof.verify(self.runs[0])["impossible_margin_bps"])
        with mock.patch.object(proof, "REPLAY_MARGIN_BPS", 398), self.assertRaisesRegex(ValueError, "insufficient"):
            self.check(self.runs)

    def test_missing_run_or_reassigned_work(self):
        with self.assertRaisesRegex(ValueError, "different replay panel"):
            self.check(self.runs[:-1])
        row = self.runs[5][0]
        for key, value, reason in (("input_sha256", "0" * 64, "different replay labels"),
                                   ("instructions", row["instructions"] + 1, "different replay panel")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                batch = [{**row, key: value}, *self.runs[5][1:]]
                self.check([*self.runs[:5], batch, *self.runs[6:]])

    def test_witness_belongs_to_a_specific_run(self):
        weights = proof.REPLAY_WEIGHTS.copy()
        key = next(iter(weights))
        weights[16, *key[1:]] = weights.pop(key)
        with mock.patch.object(proof, "REPLAY_WEIGHTS", weights), self.assertRaisesRegex(ValueError, "missing"):
            self.check(self.runs)
