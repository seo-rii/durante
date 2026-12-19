"""Clock calibration excludes deadline outcomes and every held-out executable."""
from fractions import Fraction
import json
from unittest import TestCase
from unittest.mock import patch

from . import trial_run, trial_startup as study
from .test_trial_rate import AC, TLE, fixture
from collect import Invalid


def pair(ns, target):
    return [dict(cpu=cpu, plus=ns, worker=1, target_x2=2 * target) for cpu in study.worker.CPUS]


def group(name, target):
    times = (500_000, 500_001)
    specs, panels = fixture(name, times, times)
    observations = {(name, "a"): pair(times[0], target)}
    cells = {(i, 1): dict(cpu0=[v] * 3, cpu2=[v] * 3) for i, v in enumerate((AC, TLE))}
    return dict(specs=specs, panels=panels, cells=cells, deadlines=(1,), observed=observations)


class Startup(TestCase):
    def test_registered_fit_matches_local_projection_and_both_schedules(self):
        data = study.score()
        self.assertEqual(data["candidate"], trial_run.trial.WRITEBACK)
        cv, held = data["cross_validation"], data["held_out"]
        self.assertEqual((len(cv["parameters"]), cv["cases"], held["cases"]), (24, 1660, 48))
        self.assertNotIn("density", cv["parameters"])
        frozen = study.Clock(trial_run.WORKER_RATE, trial_run.WORKER_STARTUP_NS)
        self.assertEqual(held["parameters"]["density"]["joint"], frozen.parameters())
        for report, expected, hits in ((cv, ((12643, 122, 129, 296), (12644, 121, 129, 297)), 1021),
                                       (held, ((356, 15, 1, 10), (356, 15, 1, 10)), 32)):
            self.assertEqual(report["absolute"]["joint"]["within"]["130"], hits)
            for cpu, values in zip(study.worker.CPUS, expected, strict=True):
                key = f"joint_cpu{cpu}"
                row = report["decisions"][key]
                self.assertEqual(tuple(row[k] for k in ("correct", "missed_timeouts", "false_timeouts",
                                                        "winners")), values)
                for k in ("correct", "missed_timeouts", "false_timeouts", "n"):
                    self.assertEqual(sum(t[key][k] for t in report["by_limit"].values()), row[k])

    def test_recovers_common_slope_and_startup_from_both_cores(self):
        rows = {x: pair(x, 3 * x + 7) for x in (1, 2, 3, 10, 11, 12)}
        for a, b in rows.values():
            a["target_x2"] += 1
            b["target_x2"] -= 1
        clocks = study.fit(rows)
        self.assertEqual(clocks["joint"], study.Clock(3, 7))
        self.assertEqual(clocks["startup"], study.Clock(1, 20))
        self.assertEqual(clocks["rate"], study.Clock(study.trial_rate.rate(rows)))
        rows[12] = pair(12, 10**12)
        self.assertEqual(study.fit(rows)["joint"], study.Clock(3, 7))
        with self.assertRaises(Invalid):
            study.fit({})

    def test_degenerate_or_negative_parameters_fall_back_to_a_positive_rate(self):
        for a, b in [((5, 1), (5, 2)), ((2, 5), (4, 3)), ((1, 1), (2, 5))]:
            result = study.fit(dict(a=pair(*a), b=pair(*b)))
            self.assertEqual(result["joint"], result["rate"])
            self.assertGreater(result["joint"].factor, 0)
            self.assertGreaterEqual(result["startup"].offset, 0)

    def test_censored_case_keeps_its_vote_and_fractional_nanoseconds_break_ties(self):
        g = group("x", 1_000_000)
        f = study.Clock(Fraction(1, 2), Fraction(750_000))
        clocks = dict(joint=f, startup=study.Clock(), rate=study.Clock())
        data = study.evaluate([("test", g, clocks)])
        self.assertEqual((data["cases"], data["completed"]), (2, 1))
        self.assertEqual(data["absolute"]["joint"]["median"], 1)
        self.assertEqual(data["method_ratios"], {})
        for cpu in study.worker.CPUS:
            key = f"joint_cpu{cpu}"
            self.assertEqual(data["decisions"][key]["winners"], 1)
            self.assertEqual(data["by_limit"]["1"][key]["correct"], 2)
            self.assertEqual(data["decisions"][f"plus_cpu{cpu}"]["missed_timeouts"], 1)
        self.assertEqual(g["panels"]["x"]["arms"]["plus"]["timings"]["a"][0]["estimates"][0], 500_000)

    def test_each_fold_excludes_all_of_its_own_targets_and_the_fresh_study(self):
        history = {k: group(k, t) for k, t in (("x", 1_000_000), ("y", 2_000_000))}
        fresh = group("z", 5_000_000)
        with patch.object(study.phase_summary, "studies", return_value=(history, history)), \
             patch.object(study.replay, "transfer_score", return_value=fresh), \
             patch.object(study, "load", side_effect=lambda batch, source: source):
            result = study.score()
            json.dumps(result, allow_nan=False)
            fitted = result["cross_validation"]["parameters"]
            self.assertEqual(fitted["x"]["rate"]["rate"], "4")
            self.assertEqual(fitted["y"]["rate"]["rate"], "2")
            frozen = result["held_out"]["parameters"]
            self.assertEqual(frozen["density"]["rate"]["rate"], "3")
            fresh["observed"]["z", "a"] = pair(1, 900)
            self.assertEqual(study.score()["held_out"]["parameters"], frozen)
            fresh["specs"][1]["binary_sha256"] = history["x"]["specs"][0]["binary_sha256"]
            with self.assertRaisesRegex(Invalid, "executable"):
                study.score()
        with self.assertRaisesRegex(Invalid, "problem"):
            study.disjoint([fresh, fresh])
