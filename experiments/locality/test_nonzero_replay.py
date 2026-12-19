"""A program can print the entire answer, finish counting and still fail."""
from copy import deepcopy
from unittest import TestCase, mock

from experiments.locality import nonzero_replay as study
from collect import Invalid


class NonzeroReplay(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = study.revision.read(study.ARCHIVE)

    def test_worker_exit_is_distinct_from_native_timeout_votes(self):
        self.assertEqual(study.model.fingerprint(self.archive),
                         "46fea4535102185bf3d884c4a5bd2359b64a9fef1638241b8b53bb85c8335f74")
        scores = study.score(self.archive)
        self.assertEqual((scores["native_limit_ms"], scores["worker_limit_ms"]), (96, 20_000))
        self.assertEqual(scores["native_trials"], {"Runtime Error": 25, "Time Limit Exceeded": 11})
        self.assertEqual(scores["native_by_input"], {"Runtime Error": 4, "Time Limit Exceeded": 1, "split": 1})
        self.assertEqual((scores["correct_output_exit_1"], scores["refused_predictions"]), (6, 6))

    def test_matching_output_does_not_prove_a_separate_run(self):
        data = deepcopy(self.archive)
        first, other = data["rows"][:2]
        self.assertEqual(first["stdout_sha256"], other["stdout_sha256"])
        self.assertNotEqual(first["request_sha256"], other["request_sha256"])
        data["rows"][1] = dict(first, request_sha256=other["request_sha256"])
        with self.assertRaisesRegex(Invalid, "reused worker receipt"):
            study.score(data)

    def test_public_prediction_must_reject_the_complete_envelope(self):
        with mock.patch.object(study.model, "predict", return_value={"estimated_cpu_ns": 1}):
            with self.assertRaisesRegex(Invalid, "accepted a failed execution"):
                study.score(self.archive)
        with mock.patch.object(study.model, "predict", side_effect=Invalid("different error")):
            with self.assertRaisesRegex(Invalid, "different error"):
                study.score(self.archive)

    def test_reject_successful_interrupted_or_wrong_output(self):
        for changes in (dict(exit_code=0), dict(exit_code=True), dict(status="Accepted"),
                        dict(verdict_source="stdout"), dict(stdout_truncated=True), dict(stderr="failure"),
                        dict(work_measurement_execution={}), dict(cpu_time_ms=0)):
            with self.subTest(changes=changes), self.assertRaises(Invalid):
                data = deepcopy(self.archive)
                data["rows"][0]["result"].update(changes)
                study.score(data)
        for key in ("request_sha256", "stdout_sha256", "sse_sha256"):
            with self.subTest(key=key), self.assertRaises(Invalid):
                data = deepcopy(self.archive)
                data["rows"][0][key] = ""
                study.score(data)
        with self.assertRaises(Invalid):
            data = deepcopy(self.archive)
            data["rows"][0]["result"]["work_measurement"]["complete"] = False
            study.score(data)

    def test_capture_modes_do_not_accept_each_others_results(self):
        for nonzero in (True, False):
            result = dict(self.archive["rows"][0]["result"])
            if nonzero:
                result.update(status="Accepted", exit_code=0, verdict_source="stdout")
            with self.subTest(nonzero=nonzero), mock.patch.object(study.long_worker, "execute",
                                                                 return_value=("a" * 64, result)):
                with self.assertRaisesRegex(ValueError, "failed measurement"):
                    study.long_worker.replay_registered([b"{}\n"], nonzero=nonzero)
