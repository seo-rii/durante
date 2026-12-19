"""Validate time bands against held measurements, including ties at a limit."""
from copy import deepcopy
from unittest import TestCase

from . import trial_duration as bands
from collect import Invalid


def measurements(a, b):
    return [dict(cpu=cpu, target_x2=target, worker=1_000_000,
                 timer=2_000_000, base=1_000_000, plus=2_600_000)
            for cpu, target in zip(bands.worker.CPUS, (a, b), strict=True)]


class Duration(TestCase):
    def test_shorter_reference_is_inclusive_and_requires_both_predictions(self):
        data = {("p", "a"): measurements(4_000_000, 4_000_000),
                ("p", "b"): measurements(16_000_001, 3_999_999),
                ("q", "c"): measurements(1_024_000_000, 1_024_000_001)}
        result = bands.times(data)
        self.assertEqual(list(result), ["0", "2", "512"])
        self.assertEqual(result["2"]["plus"]["within"]["130"], 1)
        self.assertEqual(result["2"]["plus"]["median_ratio"], 1.3)
        self.assertEqual(result["0"]["plus"]["within"]["130"], 0)
        self.assertEqual(result["0"]["plus"]["worst_case"], "p/b")
        self.assertEqual(sum(v["n"] for v in result.values()), 3)
        self.assertEqual(bands.times({}), {})
        for key, value in (("cpu", 2), ("worker", True), ("target_x2", 1.2), ("timer", -1)):
            changed = deepcopy(data)
            changed["p", "a"][0][key] = value
            with self.subTest(key=key), self.assertRaises(Invalid):
                bands.times(changed)

    def test_only_later_votes_choose_the_reference_and_a_tie_passes(self):
        yes, no = bands.votes.AC, bands.votes.TLE
        cells = {(0, 16): dict(cpu0=[no, yes, yes], cpu2=[yes, yes, yes]),
                 (1, 16): dict(cpu0=[yes, no, no], cpu2=[no, no, no]),
                 (2, 16): dict(cpu0=[yes, yes, no], cpu2=[no, no, no])}
        winner = dict(cases=["p/a", "p/b"], limit_ms=16, cpu0=[no, yes], cpu2=[yes, no],
                      forward=[16_000_000, 16_000_001], reverse=[16_000_000, 16_000_000],
                      forward_work=[1, 2], reverse_work=[1, 2])
        raw = [dict(v, predictions=[p, p, yes, yes]) for v, p in zip(cells.values(), (yes, no, yes))]
        group = dict(winner_cases=[winner], by_limit={"16": bands.votes.compare(raw, passes=2)})
        report = bands.deadlines(cells, dict(base=group, plus=group))
        result = report["16"]
        self.assertEqual((result["n"], result["split"], result["timeouts"]), (2, 1, 1))
        self.assertEqual(result["separated"], 1)
        self.assertEqual([result[k]["winners"] for k in ("cpu0", "cpu2", "plus", "plus_reverse")], [0, 1, 1, 0])
        self.assertEqual(result["plus"]["correct"], 2)
        self.assertEqual(result["plus_reverse"]["missed_timeouts"], 1)
        totals = bands.sum_deadlines([dict(by_limit=report), dict(by_limit={"2": result, **report})])
        self.assertEqual(list(totals), ["2", "16"])
        self.assertEqual(totals["2"], result)
        self.assertEqual(totals["16"]["plus_reverse"]["missed_timeouts"], 2)
        self.assertEqual(totals["16"]["split"], 2)
        group["by_limit"]["16"]["held_out"]["forward"]["n"] += 1
        with self.assertRaisesRegex(Invalid, "unanimous"):
            bands.deadlines(cells, dict(plus=group))
