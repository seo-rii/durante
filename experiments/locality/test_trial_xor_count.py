"""The query-count diagnostic must keep the holdout program and dictionary intact."""
from functools import partial
from statistics import median
from unittest import TestCase
from unittest.mock import patch

from . import trial_xor_count as count
from collect import Invalid


class QueryCounts(TestCase):
    def test_same_dictionary_and_full_queries(self):
        full = {r["name"]: r for r in count.trial_xornearest.cases("xornearest")}
        inputs = {r["name"]: r for r in count.cases()}
        self.assertEqual(len(inputs), 24)
        self.assertEqual(len({r["binary"] for r in inputs.values()}), 4)
        plans = count.xor.STUDY.plan()
        for width in count.xor.SIZES:
            answer = count.xor.solve(width, 1, width, count.xor.SEED)
            short = f"{width} 1 {width} {count.xor.SEED}\n".encode()
            for build in count.xor.BUILDS:
                label = f"{build}/{width}"
                original = full["xornearest/" + label + "/global"]
                one, all_queries = (inputs["xor-count/" + label + "/" + k] for k in ("one", "all"))
                self.assertEqual(dict(all_queries, name=original["name"]), original)
                self.assertEqual(one["binary"], plans["builds"][build]["binary"])
                self.assertEqual(one["stdin"], count.benchmark.sha(short))
                self.assertEqual(one["stdout"], count.benchmark.sha(b"%d %d\n" % answer))

    def test_cannot_mix_the_holdout_or_swap_measurements(self):
        for cpu in (0, 3, 2.0, True):
            with self.assertRaises(Invalid):
                count.read(cpu)
        with patch.dict(count.PINS, {1: count.PINS[2]}), self.assertRaisesRegex(Invalid, "archive"):
            count.read(1)
        with patch.object(count, "read", partial(count.trial_xornearest.read, "xornearest")):
            with self.assertRaisesRegex(Invalid, "protocol"):
                count.score()

    def test_both_cpu_medians_and_query_count_ratios(self):
        result = count.score()
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["launches"], 576)
        self.assertEqual(len(result["ratios"]), 12)
        for cpu in (1, 2):
            rows = count.read(cpu)["rows"]
            for name, pair in result["cases"].items():
                native = [r["cpu_ns"] for r in rows if r["case"] == name and r["arm"] == "native"]
                self.assertEqual(len(native), 8)
                self.assertEqual(2 * median(native), pair[cpu]["native_x2"])
            for label, ratios in result["ratios"].items():
                one, full = (result["cases"]["xor-count/" + label + "/" + k][cpu] for k in ("one", "all"))
                self.assertEqual(ratios[cpu]["native"], full["native_x2"] / one["native_x2"])
                for arm in count.PANEL.clients:
                    self.assertEqual(ratios[cpu][arm], full[arm]["first_ns"] / one[arm]["first_ns"])
