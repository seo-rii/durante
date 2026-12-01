import unittest

import assay
import beam_control


class TestSummary(unittest.TestCase):
    def setUp(self):
        self.cases = {name: {"stdout_sha256": "verified"} for name in assay.CASES}
        samples = []
        for name in assay.CASES:
            for index, mode in enumerate(assay.ORDER):
                row = dict(case=name, index=index, mode=mode, stdout_sha256="verified",
                           cpu_us=10 if mode == "native" else 30, exit_code=0, timed_out=False)
                if mode == "counted":
                    row["counter"] = dict(valid=True, complete=True, instructions=1, rep_bytes_enabled=True)
                samples.append(row)
        self.evidence = dict(panel_sha256=assay.PANEL_SHA, samples=samples)

    def test_full_medians(self):
        cells = assay.summarize(self.evidence, self.cases)
        self.assertEqual(8, len(cells))
        for cell in cells.values():
            self.assertEqual([], cell["failures"])
            self.assertEqual(3, cell["overhead"])

    def test_any_bad_sample_withholds_the_ratio(self):
        bad = [
            (0, {"exit_code": 1}), (1, {"timed_out": True}), (1, {"stdout_sha256": "different"}),
            (1, {"counter": {"complete": False, "valid": False, "reason": "missing end"}}),
        ]
        for index, change in bad:
            with self.subTest(change=change):
                row = self.evidence["samples"][index]
                original = row.copy()
                row.update(change)
                cell = assay.summarize(self.evidence, self.cases)[assay.CASES[0]]
                self.assertEqual(1, len(cell["failures"]))
                self.assertNotIn("overhead", cell)
                row.update(original)

    def test_interpreter_control_rejects_unconfirmed_flavor_or_hostname(self):
        raw = dict(hostname="other", flavors={k: {"reported": k} for k in beam_control.FLAVORS})
        with self.assertRaisesRegex(ValueError, "hostname"):
            beam_control.validate(raw, self.cases)
        raw["hostname"] = beam_control.HOSTNAME
        raw["flavors"]["emu"]["reported"] = "jit"
        with self.assertRaisesRegex(ValueError, "flavor"):
            beam_control.validate(raw, self.cases)

    def test_truncated_or_reordered_evidence(self):
        rows = self.evidence["samples"]
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaises(ValueError):
            assay.summarize(self.evidence, self.cases)
        rows[0], rows[1] = rows[1], rows[0]
        rows.pop()
        with self.assertRaises(ValueError):
            assay.summarize(self.evidence, self.cases)


if __name__ == "__main__":
    unittest.main()
