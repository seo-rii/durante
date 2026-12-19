"""Integrity, timing method and verdict checks for the two external captures."""
from collections import Counter
from copy import deepcopy
import unittest

from experiments.locality import boundary_panel, default_model as m, independent, validation


class ExternalPanels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.header, cls.rows = independent.load(validation.INPUTS)
        cls.meta, cls.limits = boundary_panel.load(validation.LIMITS, validation.INPUTS)
        cls.prices = m.read_model()

    def test_registration_and_reference_method(self):
        methods = Counter((r["language"], r["reference"], len(r["gce_samples_ns"])) for r in self.rows)
        self.assertEqual(methods, {("CPP20", "aonohako_wait_rusage", 7): 55,
                                   ("RUST2024", "aonohako_wait_rusage", 7): 32,
                                   ("RUST2024", "standalone_wait4", 6): 18})
        for header in (self.header, self.meta):
            self.assertEqual(header["model_sha256"], m.BASIS_SHA256)
            self.assertNotEqual(header["model_sha256"], m.fingerprint(self.prices))
            self.assertTrue(header["clock"])
        self.assertEqual(len(self.limits), 6)
        for row in self.limits:
            self.assertEqual([limit["boundary"] for limit in row["limits"]], ["low", "high"])
            for limit in row["limits"]:
                self.assertEqual([(t["phase"], t["rep"]) for t in limit["trials"]],
                                 [(phase, i) for phase in ("primary", "repeat") for i in (1, 2, 3)])

    def test_changed_installation_raw_work_or_target_is_rejected(self):
        for key, value in (("clock", False), ("client", self.header["v14"]),
                           ("model_sha256", "0" * 64), ("client_options", [])):
            with self.subTest(field=key), self.assertRaises(ValueError):
                independent.validate(self.header | {key: value}, self.rows)
        for key, broken in (("first", "v14"), ("gce_samples_ns", [10_000] * 7),
                            ("input_sha256", self.rows[-1]["input_sha256"]),
                            ("locality", {}), ("activity", {})):
            with self.subTest(field=key), self.assertRaises(ValueError):
                independent.validate(self.header, [self.rows[0] | {key: broken}, *self.rows[1:]])
        with self.assertRaises(ValueError):
            independent.validate(self.header, self.rows[:-1])
        rows = deepcopy(self.limits)
        rows[0]["limits"][0]["trials"][0]["status"] = "altered"
        with self.assertRaises(ValueError):
            boundary_panel.validate(self.meta, rows, validation.INPUTS)

    def test_one_prediction_for_both_limits_and_all_repeats(self):
        prices = {"ordinary": self.prices}
        result = validation.verdicts(self.limits, prices)["ordinary"]
        self.assertEqual(result["trials"]["n"] + sum(result["other"].values()), 72)
        cells = result["cells"]
        self.assertEqual(len(cells), 12)
        for low, high in zip(cells[::2], cells[1::2], strict=True):
            self.assertEqual(low["case"], high["case"])
            self.assertLess(low["limit_ms"], high["limit_ms"])
            self.assertEqual(low["predicted_ns"], high["predicted_ns"])
            self.assertFalse(high["predicted_timeout"] and not low["predicted_timeout"])

    def test_boundary_equality_and_non_timing_verdicts(self):
        row = deepcopy(self.limits[0])
        row["limits"] = [
            dict(limit_ms=2, trials=[dict(status="Accepted", verdict_source="stdout"),
                                     dict(status="Runtime Error", verdict_source="signal")]),
            dict(limit_ms=1, trials=[dict(status="Time Limit Exceeded", verdict_source="cpu_time")]),
        ]
        price = {"prices": {"launch": 2_000_000 * m.TICKS}}
        result = validation.verdicts([row], {"constant": price})["constant"]
        self.assertEqual(result["other"], {"Runtime Error": 1})
        self.assertEqual(result["trials"], dict(n=2, native_timeouts=1, false_pass=0, false_timeout=0))
        self.assertEqual(result["unanimous_limits"]["n"], 1)

    def test_native_cpu_never_enters_prediction(self):
        rows = deepcopy(self.rows)
        prices = {"ordinary": self.prices}
        for row in rows:
            row.update(problem="other", language="other", gce_samples_ns=[1], cpu_ns=1, wall_ns=1)
        self.assertEqual(validation.times(rows, prices), validation.times(self.rows, prices))


if __name__ == "__main__":
    unittest.main()
