"""Check all inputs of a submission at the same integer CPU limit."""
import random
from unittest import TestCase

from experiments.locality import submission_cpu as study


def case(binary, index, *samples):
    return dict(problem="one", language="CPP20", binary_sha256=binary, input_sha256=index,
                reference="worker", gce_samples_ns=list(samples))


class SubmissionCPU(TestCase):
    def test_independent_maxima_and_whole_ms_ties(self):
        ms = study.MS
        rows = [case("a", "x", 9 * ms, 10 * ms), case("a", "y", 10 * ms + 1, 11 * ms),
                case("b", "x", 1, 12 * ms), case("b", "y", 10 * ms, 10 * ms),
                case("c", "z", 35 * ms)]
        result = study.score(rows, [10 * ms, 9 * ms, 10 * ms + 1, 9 * ms, ms])
        self.assertEqual((result["binaries"], result["inputs"], result["singletons"]), (2, 4, 1))
        self.assertEqual(result["fixed"][0], dict(limit_ms=10, finish=0, timeout=1, uncertain=1,
                                                 false_pass=1, false_timeout=0))
        self.assertEqual(result["common_stress"], result["fixed"][0])
        self.assertEqual(result["peak_within_pct"], {"10": 2, "20": 2, "30": 2})
        self.assertEqual((result["possible_false_pass"], result["possible_false_timeout"]), (1, 0))

    def test_smallest_worst_common_limit_can_miss_both_ways(self):
        rows, estimates = [], []
        for binary, peak, prediction in (("under", 13, 9), ("over", 10, 12), ("other", 23, 22)):
            rows.extend([case(binary, "z", 123), case(binary, "y", peak * study.MS)])
            estimates.extend([123, prediction * study.MS])
        result = study.score(rows, estimates)
        self.assertEqual(result["common_stress"], dict(limit_ms=10, finish=1, timeout=2, uncertain=0,
                                                      false_pass=1, false_timeout=1))
        self.assertEqual((result["possible_false_pass"], result["possible_false_timeout"]), (2, 1))
        self.assertEqual(result, study.score(rows[::-1], estimates[::-1]))

    def test_ties_singletons_and_limits_outside_legal_range(self):
        ms = study.MS
        rows = [case("a", "x", 2, 3), case("a", "y", 1),
                case("b", "x", 600_000 * ms + 1), case("b", "y", ms)]
        result = study.score(rows, [ms, 1, 600_001 * ms + 1, 1])
        self.assertIsNone(result["common_stress"])
        self.assertEqual(result["peak_within_pct"]["20"], 1)
        self.assertEqual(study.score(rows[:1], [1])["binaries"], 0)
        self.assertEqual(study.score(rows[:2], [3, 1])["peak_within_pct"], {"10": 0, "20": 1, "30": 1})

    def test_stress_limit_matches_an_independent_scan(self):
        rng = random.Random(20261215)
        for _ in range(30):
            rows, estimates, groups = [], [], []
            for k in range(7):
                group = []
                for index in range(rng.randrange(2, 5)):
                    readings = [rng.randint(1, 20 * study.MS) for _ in range(3)]
                    ns = rng.randint(1, 20 * study.MS)
                    group.append((readings, ns))
                    rows.append(case(k, index, *readings))
                    estimates.append(ns)
                groups.append(group)
            errors = {}
            for ms in range(1, 21):
                limit = ms * study.MS
                errors[ms] = 0
                for group in groups:
                    predicted = any(ns > limit for _, ns in group)
                    if predicted:
                        errors[ms] += all(t <= limit for times, _ in group for t in times)
                    else:
                        errors[ms] += any(all(t > limit for t in times) for times, _ in group)
            worst = study.score(rows, estimates)["common_stress"]
            if max(errors.values()):
                self.assertEqual(worst["limit_ms"], max(errors, key=errors.get))
                self.assertEqual(worst["false_timeout"] + worst["false_pass"], max(errors.values()))
            else:
                self.assertIsNone(worst)

    def test_mismatched_or_duplicate_inputs_are_not_another_submission(self):
        row = case("one", "x", 100)
        for changed in ({}, {"language": "C17"}, {"problem": "two"}, {"reference": "other"},
                        {"gce_samples_ns": []}, {"gce_samples_ns": [True]}):
            other = dict(row, input_sha256="y") | changed if changed else row
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                study.score([row, other], [1, 2])
        for predictions in ([], [1, 2], [False], [0]):
            with self.assertRaises(ValueError):
                study.score([row], predictions)
