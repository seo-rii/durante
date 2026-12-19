"""Check the repeated, same-host HTTP experiment independently of the estimator fit."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from experiments.locality import contest, crossover_replay as study, long_worker as worker, revision


class Crossover(TestCase):
    def test_rotation_has_two_native_neighbors_and_no_illegal_deadline(self):
        for index in range(3):
            native = [3_000_000] * 6
            jobs = list(worker.crossover_schedule(index, native))
            self.assertEqual(len(jobs), 15)
            positions = [i for i, (arm, _) in enumerate(jobs[:9]) if arm == "metered"]
            self.assertEqual([p // 3 for p in positions], [0, 1, 2])
            self.assertEqual(sorted(p % 3 for p in positions), [0, 1, 2])
            self.assertEqual(jobs[9:].count(("tight", 2)), 3)
            self.assertEqual(jobs[9:].count(("loose", 4)), 3)
            self.assertEqual(jobs[9:11], jobs[12:10:-1])
        jobs = list(worker.crossover_schedule(0, [700_000] * 6))
        self.assertEqual(jobs[9:], [("loose", 1)] * 3)
        # 10 ms exactly gives limits 9 and 11. Half a nanosecond over
        # that median changes only the generous limit.
        for extra in (0, 1):
            samples = [10_000_000 + extra] * 3 + [10_000_000] * 3
            jobs = list(worker.crossover_schedule(0, samples))
            self.assertEqual(jobs[9:11], [("tight", 9), ("loose", 11 + extra)])
        with self.assertRaisesRegex(ValueError, "invalid crossover samples"):
            list(worker.crossover_schedule(0, [1] * 5))

    def test_only_mode_and_deadline_may_change(self):
        request = dict(work_measurement=True, limits=dict(time_ms=worker.LIMIT, memory_mb=64),
                       stdin="work_measurement", binaries=[{"data_b64": "AA=="}])
        original = worker.canonical(request)
        for arm, ms, raw in worker.crossover_requests(4, original, [3_000_000] * 6):
            expected = deepcopy(request)
            if arm == "metered":
                self.assertEqual(original, raw)
            else:
                del expected["work_measurement"]
                expected["limits"]["time_ms"] = ms
            self.assertEqual(json.loads(raw), expected)
        with self.assertRaisesRegex(ValueError, "packet"):
            list(worker.crossover_requests(4, original + b" ", []))

    @staticmethod
    def example():
        # Start from a real ordinary report. Construct all native labels,
        # SSE identities, elapsed times and local CPU clocks separately.
        original = revision.read(study.transfer.ARCHIVE)["rows"][worker.CROSSOVER_START]
        spec = dict(case="example", expected_sha256=original["stdout_sha256"], language="CPP20")
        rows = []
        for n, (arm, limit) in enumerate(worker.crossover_schedule(0, [10_000_000] * 6)):
            wire = deepcopy(original)
            wire.update(sse_sha256=study.model.fingerprint(n), request_sha256=study.model.fingerprint(arm))
            if arm != "metered":
                status = contest.TLE if arm == "tight" else contest.AC
                reason = "cpu_time_final" if arm == "tight" else "stdout"
                account = dict(selected_source="wait_rusage", wait_user_ns=10_000_000, wait_system_ns=0,
                               wait_target_ns=10_000_000, rusage_baseline_ns=0, process_clock_peak_ns=0,
                               process_clock_baseline_ns=0)
                wire["result"] = dict(exit_code=0, status=status, verdict_source=reason,
                                      cpu_time_ns=10_000_000, cpu_time_ms=10, cpu_accounting=account)
            rows.append(dict(arm=arm, limit_ms=limit, elapsed_ns=100 + n, receipt=wire))
        return spec, dict(index=0, trials=rows)

    def test_first_measurement_decides_even_if_the_other_two_agree(self):
        spec, group = self.example()
        frozen = study.model.read_model()
        checked = study.check_group(spec, group, 0, frozen, set())
        self.assertEqual(len(set(checked["estimates"])), 1)
        self.assertEqual(checked["references"], [10_000_000] * 6)
        self.assertEqual(checked["costs"]["metered"][1], 104)
        with mock.patch.object(study.worker_replay, "checked_work", return_value={}), \
                mock.patch.object(study.model, "features", return_value={}), \
                mock.patch.object(study.model, "estimate_ns", side_effect=[9_000_000, 12_000_000, 12_000_000]):
            result = study.compare([study.check_group(spec, group, 0, frozen, set())])
        score = result["verdicts"]["unanimous"]
        self.assertEqual((score["missed_timeouts"], score["false_timeouts"]), (1, 0))
        self.assertEqual(result["unanimous_flips"], 2)
        self.assertEqual(result["timing"]["within_20pct"], 1)

    def test_measured_estimates_against_unanimous_local_limits(self):
        data = study.registered_score()
        self.assertEqual((data["authority"], data["launches"]), ("diagnostic_only", 2805))
        for key, n, hits, correct, missed, early, split, flips in (
                ("all", 187, 40, 215, 134, 0, 25, 1), ("below_10ms", 146, 26, 169, 100, 0, 23, 1),
                ("at_least_10ms", 41, 14, 46, 34, 0, 2, 0)):
            row = data[key]
            self.assertEqual((row["timing"]["n"], row["timing"]["within_30pct"]), (n, hits))
            totals = row["verdicts"]
            self.assertEqual((totals["cells"], totals["trials"]["n"], totals["split_cells"]), (2 * n, 6 * n, split))
            unanimous = totals["unanimous"]
            self.assertEqual((unanimous["correct"], unanimous["missed_timeouts"], unanimous["false_timeouts"]),
                             (correct, missed, early))
            self.assertEqual(row["unanimous_flips"], flips)
        all_runs = data["all"]
        self.assertEqual((all_runs["same_estimate"], all_runs["max_change_ns"]), (58, 13534))
        self.assertAlmostEqual(all_runs["costs"]["cpu"]["ratio"], 6.030635, places=6)
        self.assertAlmostEqual(all_runs["costs"]["http"]["ratio"], 1.773336, places=6)
        checks = all_runs["reference_checks"]
        self.assertEqual(checks["local_slower"], 187)
        self.assertEqual(checks["development_p95_band"], dict(n=187, covered=175))
        self.assertEqual(checks["by_development_band"], {
            "one_side": dict(n=104, native_timeouts=3, false_pass=3, false_timeout=0),
            "straddles": dict(n=245, native_timeouts=170, false_pass=131, false_timeout=0)})
        self.assertEqual(checks["scale_bounds"]["min_errors"], 43)
        self.assertEqual(checks["scale_bounds"]["max_within_30pct"], 177)
        self.assertEqual(checks["errors_shared_by_estimate_and_both_milan_medians"], 131)
        self.assertEqual(checks["at_local_limits"]["local"],
                         dict(n=349, native_timeouts=173, false_pass=1, false_timeout=0))

    def test_offline_capture_binds_derived_requests(self):
        data = revision.read(study.ARCHIVE)
        for trial in data["rows"][0]["trials"]:
            if trial["arm"] == "tight":
                trial["receipt"]["request_sha256"] = "a" * 64
        with mock.patch.object(revision, "read", return_value=data), self.assertRaisesRegex(ValueError, "archive"):
            study.registered_score()

    def test_installed_filename_cannot_alias_a_different_schedule(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            first, repeat, alias = (root / file for file in ("first", "repeat", "alias"))
            other = {"trial": 2}
            pins = {first: study.model.fingerprint({"trial": 1}), repeat: study.model.fingerprint(other)}
            revision.write(repeat, other)
            first.symlink_to(repeat)
            alias.symlink_to(repeat)
            self.assertEqual(study.read_capture(alias, pins), other)
            with self.assertRaisesRegex(ValueError, "archive"):
                study.read_capture(first, pins)

    def test_each_clock_uses_the_same_deadline_and_excludes_split_votes(self):
        row = dict(references=[1_000_001] * 3 + [999_999] * 3, estimates=[1_000_000],
                   cells=[dict(native={contest.TLE: 3}, limit_ms=1),
                          dict(native={contest.AC: 1, contest.TLE: 2}, limit_ms=2)])
        spec = dict(gce_samples_ns=[1_000_000, 1_000_001], peer_samples_ns=[1_000_000])
        checked = study.reference_checks([row], [spec])
        self.assertEqual(checked["errors_shared_by_estimate_and_both_milan_medians"], 0)
        baselines = checked["at_local_limits"]
        self.assertEqual(baselines["milan_first"]["n"], 1)
        self.assertEqual(baselines["milan_first"]["false_pass"], 0)
        self.assertEqual(baselines["milan_repeat"]["false_pass"], 1)
        self.assertEqual(baselines["local"]["false_pass"], 1)

    def test_first_estimate_band_and_half_nanosecond_median(self):
        # The first upper bound equals the 2 ms limit. The median of the
        # uncensored native samples exceeds the bound by half a nanosecond.
        estimate = 2_000_000 * 1000 // 1911
        self.assertEqual(study.model.development_band(estimate, study.model.read_model())[1], 2_000_000)
        row = dict(references=[2_000_000, 2_000_001] * 3, estimates=[estimate, 2_000_001, 2_000_001],
                   cells=[dict(native={contest.TLE: 3}, limit_ms=2),
                          dict(native={contest.AC: 1, contest.TLE: 2}, limit_ms=1)])
        spec = dict(gce_samples_ns=[2_000_000], peer_samples_ns=[2_000_001])
        checked = study.reference_checks([row], [spec])
        self.assertEqual(checked["development_p95_band"], dict(n=1, covered=0))
        self.assertEqual(checked["by_development_band"], {
            "one_side": dict(n=1, native_timeouts=1, false_pass=1, false_timeout=0),
            "straddles": dict(n=0, native_timeouts=0, false_pass=0, false_timeout=0)})

    def test_rescaling_is_separate_and_exact_at_timeout_boundary(self):
        cells = [dict(limit_ms=1, native={contest.AC: 3}, predicted=contest.AC)]
        row = dict(references=[1_000_000] * 6, estimates=[2_000_001, 1, 1], cells=cells)
        original = deepcopy(row)
        for denominator, false in ((4_000_002, 0), (4_000_001, 0), (4_000_000, 1)):
            # Round a half nanosecond up, then apply a strict > timeout.
            scores = study.rescaled([row], study.Fraction(2_000_000, denominator))
            self.assertEqual(scores["verdicts"]["unanimous"]["false_timeouts"], false)
        self.assertEqual(row, original)

    def test_no_omissions_reorders_or_reused_responses(self):
        spec, group = self.example()
        for tag in ("short", "index", "order", "limit", "wire", "body", "cpu", "answer", "elapsed"):
            changed = deepcopy(group)
            trials = changed["trials"]
            row = trials[1]["receipt"]
            if tag == "short":
                trials.pop()
            elif tag == "index":
                changed["index"] = False
            elif tag == "order":
                trials.reverse()
            elif tag == "limit":
                trials[9]["limit_ms"] += 1
            elif tag == "wire":
                row["sse_sha256"] = trials[0]["receipt"]["sse_sha256"]
            elif tag == "body":
                row["request_sha256"] = "a" * 64
            elif tag == "cpu":
                row["result"]["cpu_time_ns"] += 1
            elif tag == "answer":
                row["stdout_sha256"] = "f" * 64
            elif tag == "elapsed":
                trials[1]["elapsed_ns"] = 0
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                study.check_group(spec, changed, 0, study.model.read_model(), set())
