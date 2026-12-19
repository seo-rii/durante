"""A constant time conversion gets no votes, problems or executables from the test set."""
from copy import deepcopy
from fractions import Fraction
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from . import trial_rate as study
from collect import Invalid

AC, TLE = study.limits.votes.AC, study.limits.votes.TLE


def fixture(name, forward, reverse):
    specs, timings = [], {}
    for method, first, second in zip(("a", "b"), forward, reverse, strict=True):
        specs.append(dict(problem=name, label=method, case=name + "/" + method, method=method,
                          input_sha256=name, binary_sha256=name + method))
        timings[method] = [dict(case=method, spec=dict(problem=name), estimates=[ns, 1], references=[1], work=ns)
                           for ns in (first, second)]
    panels = {name: dict(arms=dict(plus=dict(timings=timings), base=dict(timings=deepcopy(timings))))}
    return specs, panels


class TrialRate(TestCase):
    def test_median_of_paired_ratios_instead_of_pooling_schedules(self):
        def pair(a, b, ns):
            return [dict(cpu=0, target_x2=a, plus=ns), dict(cpu=2, target_x2=b, plus=ns)]

        observations = dict(a=pair(1, 3, 1), b=pair(7, 9, 1), c=pair(5, 1, 2))
        self.assertEqual(study.rate(observations), Fraction(1))
        self.assertEqual(study.rate(dict(c=observations["c"], a=observations["a"])), Fraction(7, 8))
        for data in ({}, dict(a=pair(0, 1, 1)), dict(a=pair(1, 1, 0)), dict(a=observations["a"][::-1])):
            with self.assertRaises(Invalid):
                study.rate(data)

    def test_inclusive_deadline_and_identical_inputs_under_each_clock(self):
        ns = 3_000_000
        specs, panels = fixture("p", (ns, ns + 1), (ns + 1, ns))
        original = deepcopy(panels)
        cells = {(0, 1): dict(cpu0=[TLE, AC, AC], cpu2=[AC] * 3),
                 (1, 1): dict(cpu0=[AC, TLE, TLE], cpu2=[TLE] * 3)}
        result = study.decisions(specs, cells, panels, (1,), Fraction(1, 3))
        self.assertEqual(result["plus_cpu0"]["false_timeouts"], 1)
        self.assertEqual(result["scaled_cpu0"], dict(n=2, correct=2, missed_timeouts=0,
                                                    false_timeouts=0, separated=1, winners=1))
        self.assertEqual(result["scaled_cpu2"], dict(n=2, correct=0, missed_timeouts=1,
                                                    false_timeouts=1, separated=1, winners=0))
        self.assertEqual(result["worker_cpu0"]["correct"], 0)
        self.assertEqual(panels, original)
        cells[0, 1]["cpu2"][2] = TLE
        result = study.decisions(specs, cells, panels, (1,), Fraction(1, 3))
        self.assertTrue(all(r["n"] == 1 and r["separated"] == 0 for r in result.values()))

    def setUp(self):
        self.campaign = SimpleNamespace(candidate="frozen", groups={"extension": {}, "transfer": {}})
        self.studies, self.batches = {}, {}
        # Deliberately put transfer after two evaluation batches.
        for name in ("searches", "extension", "transfer", "workloads"):
            times = (10, 5) if name == "transfer" else (13, 13)
            specs, panels = fixture(name, times, times)
            self.studies[name] = dict(candidate=self.campaign.candidate, panels=panels)
            self.batches[name] = SimpleNamespace(studies=panels, specs=specs, deadlines=(1,))
        self.enterContext(patch.object(study.phase_summary, "studies", return_value=(self.studies, self.batches)))
        self.enterContext(patch.object(study.limits, "TRANSFER", self.batches["transfer"]))
        self.enterContext(patch.object(study.limits, "registered", side_effect=lambda b: b.specs))

        def runs(cpu, batch):
            # The second case times out at the longest limit. Keep it in
            # deadline comparisons but never use a partial duration.
            records = [dict(index=i, limit_ms=1, receipt=dict(result=dict(
                status=TLE if i else AC, cpu_time_ns=1_000_001 if i else ns)))
                       for i in (0, 1) for ns in (99, 4, 6)]
            return dict(rows=[dict(trials=records)])

        cells = {(i, 1): dict(cpu0=[v] * 3, cpu2=[v] * 3) for i, v in enumerate((AC, TLE))}
        self.enterContext(patch.object(study.limits, "read", side_effect=runs))
        self.enterContext(patch.object(study.limits, "vote_cells", return_value=cells))

    def test_calibration_is_frozen_before_scoring_censored_and_uncensored_cases(self):
        report = study.score(self.campaign)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["calibration"], dict(batch="transfer", cases=2, completed=1, factor=0.5,
                                                     numerator=1, denominator=2))
        self.assertNotIn("transfer", report["batches"])
        self.assertEqual(report["late_batches"], ["searches", "workloads"])
        for key, count in (("held_out", 3), ("late", 2)):
            total = report[key]
            self.assertEqual((total["cases"], total["completed"]), (2 * count, count))
            self.assertEqual(total["decisions"]["scaled_cpu0"]["n"], 2 * count)
            self.assertEqual(total["decisions"]["scaled_cpu0"]["missed_timeouts"], count)
            self.assertEqual(total["absolute"]["plus"]["within"]["130"], 0)
            # 6.5 / 5 is exactly 1.30. Rounding 6.5 to 7 first would lose this hit.
            self.assertEqual(total["absolute"]["scaled"]["within"]["130"], count)

        panels = self.studies["searches"]["panels"]
        panels["searches"]["arms"]["plus"]["timings"]["a"][1]["estimates"][0] = 14
        changed = study.score(self.campaign)
        self.assertEqual(changed["calibration"], report["calibration"])
        self.assertEqual(changed["late"]["absolute"]["scaled"]["within"]["130"], 1)
        self.assertEqual(changed["batches"]["extension"], report["batches"]["extension"])

    def test_only_new_studies_count_as_late_in_each_campaign(self):
        self.campaign.groups["searches"] = {}
        result = study.score(self.campaign)
        self.assertEqual(result["late_batches"], ["workloads"])
        self.assertEqual(result["late"], result["batches"]["workloads"])
        self.campaign.groups["workloads"] = {}
        self.assertNotIn("late", study.score(self.campaign))

    def test_no_repeated_calibration_executable_or_changed_candidate(self):
        s = self.batches["extension"].specs[0]
        s["binary_sha256"] = self.batches["transfer"].specs[0]["binary_sha256"]
        with self.assertRaisesRegex(Invalid, "executable"):
            study.score(self.campaign)
        self.studies["extension"]["candidate"] = "different"
        with self.assertRaisesRegex(Invalid, "mixed"):
            study.score(self.campaign)
