"""Guard the independent row inputs, native brackets and both measurements."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import row_origins as controls
from collect import Invalid


class OriginControls(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = controls.cases()
        cls.frozen = controls.model.read_model()

    def test_distinct_schedules_and_common_binary(self):
        self.assertEqual(len(self.specs), 46)
        self.assertEqual(len({s["binary"] for s in self.specs}), 8)
        self.assertEqual(len({s["stdin"] for s in self.specs}), 41)
        self.assertEqual(Counter(s["name"].split("/", 1)[0] for s in self.specs),
                         dict(copied=6, walk=12, motion=16, interleave=12))
        self.assertEqual({s["binary"] for s in self.specs if s["name"].startswith(("motion/", "interleave/"))},
                         {controls.row_motion.BINARY_SHA256})
        forward, reverse = [list(controls.entry.schedule(self.specs, cpu, controls.PANEL))
                            for cpu in controls.PANEL.cpus]
        for (a, order), (b, other) in zip(forward, reversed(reverse), strict=True):
            self.assertEqual(a, b)
            self.assertEqual(order[:4] + order[-4:], ("native",) * 8)
            self.assertEqual(other[:4] + other[-4:], ("native",) * 8)
            self.assertEqual(order[4:8], tuple("plus" if k == "base" else "base" for k in other[4:8]))

    def test_pinned_output_oracles_and_unchanged_counters(self):
        for cpu in (True, 0, 3, 1.0):
            with self.assertRaises(Invalid):
                controls.read(cpu)
        with patch.dict(controls.PINS, {1: "0" * 64}), self.assertRaises(Invalid):
            controls.read(1)
        data = controls.read(1)
        for field in ("instructions", "movs_bytes", "stos_bytes"):
            bad = deepcopy(data)
            bad["rows"][4][field] += 1
            with self.assertRaisesRegex(Invalid, "instruction or REP"):
                controls.checked(bad, 1, self.specs, self.frozen)
        bad = deepcopy(data)
        bad["rows"][4]["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(Invalid, "non-delay"):
            controls.checked(bad, 1, self.specs, self.frozen)
        bad = deepcopy(data)
        bad["rows"][0]["stdout_sha256"] = "0" * 64
        with self.assertRaises(Invalid):
            controls.checked(bad, 1, self.specs, self.frozen)

    def test_median_and_worse_core_use_first_estimate(self):
        def arms(core):
            first = dict(worker_ns=130 if core == 1 else 100, activity=dict(load_delay_x4=10))
            second = dict(first, worker_ns=900)
            return dict(native=[10, 80, 90, 90, 110, 110, 120, 990], base=[first, second],
                        plus=[dict(first, worker_ns=100 if core == 1 else 131), second])

        groups = {cpu: {"walk/a": arms(cpu), "interleave/b": arms(cpu)} for cpu in controls.PANEL.cpus}
        result = controls.compare(groups)
        for key in ("screen", "interleave"):
            self.assertEqual(result[key]["base"]["within"]["130"], 1)
            self.assertEqual(result[key]["plus"]["within"]["130"], 0)
            self.assertEqual(result[key]["base"]["repeat_changes"], 2)
        del groups[1]["walk/a"]
        with self.assertRaises(Invalid):
            controls.compare(groups)

    def test_real_schedule_separates_input_cohorts(self):
        result = controls.score()
        self.assertEqual(result["launches"], 1104)
        self.assertFalse(result["trusted_verdict_eligible"])
        for arm in controls.CLIENTS:
            self.assertEqual(result["screen"][arm]["n"], 34)
            self.assertEqual(result["interleave"][arm]["n"], 12)
        for spec in self.specs:
            self.assertEqual(set(result["cases"][spec["name"]]), {1, 2})
