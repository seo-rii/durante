"""A repeated submission must fail on an identical input even across two independent schedules."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_compute_repeat as study
from .device_votes import AC, TLE
from collect import Invalid


class ComputeRepeat(TestCase):
    def test_return_intervals_and_subset_sums_repeat_the_complete_native_grid(self):
        for cpu in (True, 1, 2.0):
            with self.subTest(cpu=cpu), self.assertRaises(Invalid):
                study.read_reuse(cpu)
        pair = study.worker.REUSE
        votes, controls = study.repeated(pair=pair, reader=study.read_reuse)
        specs = study.worker.packets(pair[0])
        limits = study.worker.REUSE_SET.deadlines
        self.assertEqual(votes.keys(), {(s["case"], limit) for s in specs for limit in limits})
        self.assertEqual(controls.keys(), {s["case"] for s in specs})
        self.assertTrue(all(len(times) == 4 and all(t > 0 for t in times) for times in controls.values()))
        with self.assertRaises(Invalid):
            study.repeated(pair=pair, reader=lambda cpu: study.worker.read(pair[0], cpu))

    def test_neither_archives_nor_cpu_orders_can_cross_problem_groups(self):
        worker = study.worker
        for bad in (worker.COMPUTE[::-1], (worker.COMPUTE[0], worker.OPERANDS[1]),
                    (worker.COMPUTE[0], worker.COMPUTE[0])):
            with self.subTest(pair=bad), self.assertRaisesRegex(Invalid, "different worker schedules"):
                study.repeated(pair=bad)
        with self.assertRaises(Invalid):
            study.repeated(reader=lambda cpu: study.read(2 - cpu))
        with self.assertRaisesRegex(ValueError, "wrong accepted result"):
            study.repeated(reader=lambda cpu: worker.read(worker.OPERANDS[0], cpu))

    def test_different_failing_inputs_do_not_count_as_eight_agreeing_votes(self):
        left, right = names = ("q/gcc-method/1/a", "q/gcc-method/1/b")
        times = {n: [10] * 4 for n in names}
        readings = {a: {n: [2_000_000] * 4 for n in names} for a in study.comparison.CLIENTS}

        def recording(failed):
            return {(n, 2): {cpu: [AC, TLE, TLE] if n in failed else [TLE, AC, AC]
                             for cpu in ("cpu0", "cpu2")} for n in names}, times

        split = study.evaluate(readings, recording({left}), recording({right}))
        row, = split["rows"]
        self.assertEqual((row["original"], row["repeat"], row["pooled"]), (TLE, TLE, None))
        self.assertEqual(row["timeouts"], [])
        self.assertEqual(split["results"]["pooled"]["submissions"]["excluded"], 1)
        same = study.evaluate(readings, recording({left, right}), recording({right}))
        row, = same["rows"]
        self.assertEqual((row["pooled"], row["timeouts"]), (TLE, [right]))
        verdicts = same["results"]["pooled"]["submissions"]
        self.assertEqual(verdicts["correct_out_of_four"]["plus"], [1, 0, 0, 0, 0])
        with self.assertRaisesRegex(Invalid, "inputs"):
            study.evaluate(dict(readings, plus={left: [1] * 4}), recording(set()), recording(set()))

    def test_reject_original_receipts_as_a_repeat(self):
        with patch.object(study, "read", side_effect=lambda cpu: study.worker.read("compute-native", cpu)):
            with self.assertRaises(Invalid):
                study.repeated()
        for bad in (True, 1, 2.0):
            with self.subTest(cpu=bad), self.assertRaises(Invalid):
                study.read(bad)

    def test_replay_both_sets_without_changing_the_original_scores(self):
        result = study.score()
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual(result["native_launches"], 6144)
        self.assertEqual(len({(r["program"], r["ms"]) for r in result["rows"]}), 64)
        self.assertEqual(result["control_change"]["inputs"], 64)
        for row in result["rows"]:
            self.assertEqual(row["pooled"] == TLE, bool(row["timeouts"]))
        for key, count in (("submissions", 64), ("input_limits", 512)):
            for phase in ("original", "repeat", "pooled"):
                stats = result["results"][phase][key]
                for arm in study.comparison.CLIENTS:
                    self.assertEqual(sum(stats["correct_out_of_four"][arm]) + stats["excluded"], count)
        self.assertEqual(result["results"]["original"]["submissions"]["correct_out_of_four"]["plus"],
                         [7, 0, 0, 0, 55])
        for arm in study.comparison.CLIENTS:
            pooled = result["results"]["pooled"]
            self.assertEqual(pooled["submissions"]["correct_out_of_four"][arm], [6, 0, 0, 0, 53])
            self.assertEqual(pooled["input_limits"]["correct_out_of_four"][arm], [20, 0, 0, 0, 474])
        self.assertEqual(result["results"]["pooled"]["submissions"]["excluded"], 5)
        mixed = next(row for row in result["rows"] if (row["program"], row["ms"]) == ("rectsum/gcc-integral", 8))
        self.assertEqual((mixed["original"], mixed["repeat"], mixed["pooled"]), (AC, None, None))
