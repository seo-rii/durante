"""Check the calibration controls and verdict accounting without opening test labels."""
from unittest import TestCase, mock

from experiments.locality import analyze, default_model as m, validation


class Calibration(TestCase):
    def setUp(self):
        self.capture = analyze.read(m.HERE / "results.json")
        self.engine = {k: self.capture["meta"]["sha256"][alias]
                       for k, alias in (("client", "v15"), ("drrun", "drrun"), ("v14", "v14"))}

    def controls(self):
        with mock.patch.object(analyze, "read", side_effect=lambda path:
                               self.capture if path == m.HERE / "results.json" else self.read(path)):
            return m.controls(self.engine)

    read = staticmethod(analyze.read)

    def test_repeated_index_is_not_a_repetition(self):
        rows = [r for r in self.capture["rows"] if r["arm"] == "v15" and r["case"] == m.CALIBRATION_WALKS[0]]
        rows[-1].update(rows[0])
        with self.assertRaisesRegex(ValueError, "control"):
            self.controls()

    def test_incompatible_capture_and_baseline(self):
        previous = self.capture["meta"]
        for key, value in (("clock", False), ("aslr_disabled", False), ("successor", "omitted"),
                           ("repeats", True), ("client_options", [])):
            self.capture["meta"] = previous | {key: value}
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "control"):
                self.controls()
        self.capture["meta"] = previous
        self.engine["v14"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "control"):
            self.controls()


class Decisions(TestCase):
    def test_warning_partitions_all_decisions_including_wrong_ones(self):
        # A 2 ms prediction with a 2x factor spans [1, 4] ms. Exactly
        # at the high end the entire band fits under the deadline.
        row = dict(case="same", limits=[
            dict(limit_ms=1, trials=[dict(status="Accepted", verdict_source="stdout"),
                                     dict(status="Wrong Answer", verdict_source="stdout")]),
            dict(limit_ms=4, trials=[dict(status="Time Limit Exceeded", verdict_source="cpu_time_final")])])
        prices = {"ordinary": dict(training={"p95_error_factor_x1000": 2000})}
        with mock.patch.object(validation, "times", return_value={"ordinary": [2_000_000]}):
            result = validation.verdicts([row], prices)["ordinary"]
        self.assertEqual(result["trials"]["n"], 3)
        # Both output verdicts agree that the computation finished in time.
        self.assertEqual(result["unanimous_limits"], dict(n=2, native_timeouts=1, false_timeout=1, false_pass=1))
        self.assertEqual([c["development_band_straddles_limit"] for c in result["cells"]], [True, False])
        by_band = result["by_development_band"]
        self.assertEqual(by_band["straddles"]["false_timeout"], 2)
        self.assertEqual(by_band["one_side"]["false_pass"], 1)

    def test_cpu_and_wall_verdict_sources_stay_distinguishable(self):
        timeout = "Time Limit Exceeded"
        trials = [dict(status=timeout, verdict_source="cpu_time", reason="cpu limit")] * 2 + [
            dict(status=timeout, verdict_source="wall_time", reason="wall limit"),
            dict(status="Accepted", verdict_source="stdout", reason=None),
            dict(status="Wrong Answer", verdict_source="stdout", reason="mismatch"),
            dict(status="Runtime Error", verdict_source="signal", reason="failure")]
        row = dict(case="fixed", limits=[dict(limit_ms=1, trials=trials)])
        with mock.patch.object(validation, "times", return_value={"frozen": [1_000_000]}):
            verdicts = validation.verdicts([row], {})["frozen"]
        self.assertEqual(verdicts["trials"], {"n": 4, "native_timeouts": 2,
                                               "false_pass": 2, "false_timeout": 0})
        self.assertEqual(verdicts["unanimous_limits"]["n"], 0)
        self.assertEqual(verdicts["other"], {timeout: 1, "Runtime Error": 1})
        self.assertEqual(verdicts["cells"][0]["native"],
                         {timeout: 3, "Accepted": 1, "Wrong Answer": 1, "Runtime Error": 1})
        self.assertEqual(verdicts["native_outcomes"], [trial | {"count": trials.count(trial)}
                                                      for trial in trials[1:]])

    def test_unconfirmed_timeouts_cannot_make_a_cpu_decision_unanimous(self):
        timeout = "Time Limit Exceeded"
        cpu = dict(status=timeout, verdict_source="cpu_time")
        prices = {"ordinary": dict(training={"p95_error_factor_x1000": 2000})}
        for source in (None, "wall_time", "cpu", "cpu_time_cgroup", "cpu_time_cgroup_final"):
            unknown = dict(status=timeout, reason="cpu limit")
            if source is not None:
                unknown["verdict_source"] = source
            row = dict(case="mixed", limits=[dict(limit_ms=1, trials=[cpu, unknown]),
                                             dict(limit_ms=4, trials=[unknown])])
            with self.subTest(source=source), mock.patch.object(
                    validation, "times", return_value={"ordinary": [2_000_000]}):
                result = validation.verdicts([row], prices)["ordinary"]
                self.assertEqual(result["trials"], dict(n=1, native_timeouts=1, false_pass=0, false_timeout=0))
                self.assertEqual(result["other"], {timeout: 2})
                self.assertEqual(result["unanimous_limits"]["n"], 0)
                self.assertEqual(result["by_development_band"]["straddles"]["n"], 1)
                self.assertEqual(result["by_development_band"]["one_side"]["n"], 0)
