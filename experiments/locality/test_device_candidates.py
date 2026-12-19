"""Check that each archived campaign uses a single pair of binaries."""
from unittest import TestCase
from unittest.mock import patch

from . import device_candidates as candidates
from collect import Invalid


class Candidates(TestCase):
    def test_reject_unregistered_or_swapped_captures(self):
        with self.assertRaisesRegex(Invalid, "unknown candidate"):
            candidates.registered_score("../adaptive")
        client, cases, historical = candidates.PINS["adaptive"]
        for entry in ((client, historical, cases), (client, cases, cases)):
            with patch.dict(candidates.PINS, adaptive=entry), self.assertRaisesRegex(Invalid, "measurements"):
                candidates.registered_score("adaptive")
        with patch.dict(candidates.PINS, adaptive=(candidates.trial.CONTROL, cases, historical)):
            with self.assertRaisesRegex(Invalid, "distinct diagnostic"):
                candidates.registered_score("adaptive")

    def check_pair(self, name, *, false_passes=0, false_timeouts=0):
        result = candidates.registered_score(name)
        cases, history = result["cases"], result["historical"]
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual((cases["launches"], history["launches"]), (1920, 2616))
        libraries = cases["header"]["binaries"]
        self.assertEqual((libraries["control"], libraries["altered"]), (candidates.trial.CONTROL, result["client"]))
        self.assertEqual(history["meta"]["clients"], dict(base=libraries["control"], plus=libraries["altered"]))
        self.assertEqual(cases["first_cpu"]["ratios"]["algorithms"],
                         dict(n=240, agreed=234, order=222, within=229))
        limits = dict(n=624, split=12, native_timeouts=249, false_pass=0, false_timeout=0)
        self.assertEqual(history["worker"]["limits"], limits)
        self.assertEqual(len(history["direct"]), 2)
        for batch in history["direct"]:
            for arm in ("base", "plus"):
                expected = dict(limits, false_pass=false_passes, false_timeout=false_timeouts)
                self.assertEqual(batch[arm]["limits"], expected if arm == "plus" else limits)
        self.assertEqual(history["cost"]["pairs"], 1308)
        return cases["scores"], history["direct"]

    def check_cases(self, scores, arm, order, ratio, slow, below, winners, deadlines):
        row = scores[arm]
        self.assertEqual(row["ratios"]["algorithms"], dict(n=240, agreed=234, order=order, within=ratio))
        self.assertEqual(row["slowdowns"]["200"], dict(far=65, near=168, detected=slow, below=below, reversed=0))
        w = row["winners"]
        self.assertEqual((w["n"], w["distinct_pairs"]), (151, 110))
        self.assertEqual(tuple(w[k]["correct"] for k in ("forward", "reverse")), winners)
        d = row["deadlines"]
        self.assertEqual((d["held"], d["bracketed"]), (3676, 450))
        self.assertEqual((d["forward_correct"], d["reverse_correct"]), deadlines)

    def test_unified_regression(self):
        # A higher score on the development programs alone would have
        # hidden these six failures on historical deadline labels.
        scores, direct = self.check_pair("unified", false_timeouts=6)
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 159, 65, 150, (124, 123), (3589, 3588))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 159)

    def test_balanced(self):
        scores, direct = self.check_pair("balanced")
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3551))
        self.check_cases(scores, "altered", 221, 160, 65, 150, (124, 123), (3590, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 171)

    def test_phase(self):
        scores, direct = self.check_pair("phase")
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 163, 65, 150, (125, 125), (3590, 3590))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_arithmetic(self):
        scores, direct = self.check_pair("arithmetic")
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 163, 65, 150, (125, 125), (3591, 3592))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_feedback(self):
        scores, direct = self.check_pair("feedback")
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 163, 65, 150, (125, 125), (3590, 3591))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_rotation(self):
        scores, direct = self.check_pair("rotation")
        self.check_cases(scores, "control", 212, 144, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 163, 65, 150, (125, 125), (3591, 3590))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_traffic(self):
        scores, direct = self.check_pair("traffic")
        self.check_cases(scores, "control", 212, 144, 61, 147, (98, 98), (3550, 3551))
        self.check_cases(scores, "altered", 221, 163, 65, 150, (125, 125), (3592, 3592))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_footprint(self):
        scores, direct = self.check_pair("footprint")
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 99), (3550, 3551))
        self.check_cases(scores, "altered", 221, 161, 65, 150, (125, 125), (3590, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_overlap(self):
        scores, direct = self.check_pair("overlap")
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 150, (125, 125), (3590, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_depth(self):
        scores, direct = self.check_pair("depth")
        self.check_cases(scores, "control", 212, 145, 61, 146, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 161, 65, 150, (125, 125), (3590, 3590))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_cursors(self):
        scores, direct = self.check_pair("cursors")
        self.check_cases(scores, "control", 212, 145, 61, 146, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 150, (125, 125), (3589, 3590))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_resident(self):
        scores, direct = self.check_pair("resident")
        self.check_cases(scores, "control", 212, 145, 61, 147, (99, 98), (3552, 3550))
        self.check_cases(scores, "altered", 221, 161, 65, 150, (125, 125), (3588, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_recurrence(self):
        scores, direct = self.check_pair("recurrence")
        self.check_cases(scores, "control", 212, 144, 61, 146, (99, 98), (3551, 3550))
        self.check_cases(scores, "altered", 221, 160, 65, 150, (125, 125), (3588, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_traversal(self):
        scores, direct = self.check_pair("traversal", false_passes=2)
        self.check_cases(scores, "control", 212, 145, 61, 147, (99, 98), (3551, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 150, (125, 125), (3589, 3588))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_layout(self):
        scores, direct = self.check_pair("layout", false_passes=2)
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 150, (125, 125), (3589, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_address(self):
        scores, direct = self.check_pair("address", false_passes=2)
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3551, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 150, (125, 125), (3588, 3589))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_writeback(self):
        scores, direct = self.check_pair("writeback", false_passes=2)
        self.check_cases(scores, "control", 212, 145, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 149, (125, 125), (3585, 3585))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_branches(self):
        scores, direct = self.check_pair("branches", false_passes=2)
        self.check_cases(scores, "control", 212, 144, 61, 147, (98, 98), (3550, 3550))
        self.check_cases(scores, "altered", 221, 162, 65, 149, (125, 125), (3585, 3586))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 173)

    def test_adaptive(self):
        scores, direct = self.check_pair("adaptive")
        self.check_cases(scores, "control", 212, 145, 61, 147, (99, 99), (3551, 3551))
        self.check_cases(scores, "altered", 222, 158, 65, 147, (116, 116), (3569, 3570))
        for batch in direct:
            self.assertEqual(batch["plus"]["groups"]["third"]["within_30pct"], 172)
