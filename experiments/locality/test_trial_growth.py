"""The CPU used by a larger input is a difference, never a fitted price."""
from copy import deepcopy
from unittest import TestCase

from . import trial_growth as growth
from collect import Invalid


def fixture():
    labels = ["gcc-sum/2/flat", "gcc-sum/8/flat", "gcc-sum/16/flat"]
    specs, observations, timings = [], {}, {}
    for i, label in enumerate(labels):
        specs.append(dict(problem="sum", label=label, binary_sha256="same-file"))
        rows, direct = [], []
        # The first worker and both later worker readings share an extra
        # constant. The two later worker readings average to a half ns.
        for cpu in growth.worker.CPUS:
            t = 100 + i * 50 + cpu
            rows.append(dict(cpu=cpu, worker=t + 501, target_x2=2 * (t + 500) + 1,
                             timer=t + 2, base=t, plus=100 + i * 65))
            direct.append(dict(case=label, references=[t + 2, t - 1, t, t + 1]))
        timings[label] = direct
        observations["sum", label] = rows
    arm = dict(timings=timings, sizes=dict(pairs=list(zip(labels, labels[1:]))))
    panel = dict(arms=dict(base=arm, plus=deepcopy(arm)))
    return {"sum": panel}, specs, observations


class Growth(TestCase):
    def test_same_file_with_a_constant_cost(self):
        panels, specs, obs = fixture()
        data = growth.summary(panels, specs, obs)
        self.assertEqual(data["median_delta_ns"], 500.5)
        self.assertEqual(data["by_problem"]["sum"]["cases"], 3)
        # An exact 1.30x difference passes on both CPUs.
        for reference, clear in (("worker", 0), ("timer", 1)):
            result = data[reference]
            self.assertEqual((result["n"], result["larger"], result["clear_125"]), (1, 1, clear))
            for row in result["readings"].values():
                self.assertEqual((row["nonpositive"], row["within_130"]), (0, 1))
            self.assertEqual(result["readings"]["base"]["levels"], clear)
        large = obs["sum", specs[-1]["label"]][1]
        large["plus"] += 1
        self.assertEqual(growth.summary(panels, specs, obs)["worker"]["readings"]["plus"]["within_130"], 0)
        large["plus"] = 99
        data = growth.summary(panels, specs, obs)
        self.assertEqual(data["worker"]["readings"]["plus"]["nonpositive"], 1)
        self.assertEqual(data["worker"]["readings"]["plus"]["within_200"], 0)
        large["target_x2"] = 1
        data = growth.summary(panels, specs, obs)
        self.assertEqual(data["worker"]["larger"], 0)
        self.assertEqual(data["timer"]["larger"], 1)

    def test_censoring_does_not_change_endpoints(self):
        panels, specs, obs = fixture()
        obs.pop(("sum", specs[1]["label"]))
        self.assertEqual(growth.summary(panels, specs, obs)["worker"]["n"], 1)
        obs.pop(("sum", specs[2]["label"]))
        data = growth.summary(panels, specs, obs)
        self.assertEqual((data["censored"], data["worker"]["n"]), (1, 0))
        data = growth.summary(panels, specs[:-1], obs)
        self.assertEqual((data["outside_worker"], data["censored"], data["worker"]["n"]), (1, 0, 0))

    def test_mismatched_clocks_files_or_size_axis(self):
        panels, specs, obs = fixture()
        with self.assertRaisesRegex(Invalid, "grid"):
            growth.summary(panels, specs[1:], obs)
        changed = deepcopy(specs)
        changed[0]["binary_sha256"] = "other-file"
        with self.assertRaisesRegex(Invalid, "executable"):
            growth.summary(panels, changed, obs)
        changed = deepcopy(obs)
        changed["sum", specs[2]["label"]].reverse()
        with self.assertRaisesRegex(Invalid, "misaligned"):
            growth.summary(panels, specs, changed)
        panels["sum"]["arms"]["base"]["sizes"]["pairs"].reverse()
        self.assertEqual(growth.summary(panels, specs, obs)["timer"]["n"], 1)
        panels["sum"]["arms"]["base"]["sizes"]["pairs"].pop()
        with self.assertRaisesRegex(Invalid, "size axis"):
            growth.summary(panels, specs, obs)
