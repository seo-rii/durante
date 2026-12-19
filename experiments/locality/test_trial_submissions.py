"""Submission decisions depend on the slowest input of the same build."""
from fractions import Fraction
from itertools import combinations_with_replacement
from unittest import TestCase

from . import trial_submissions as study
from .device_votes import AC, TLE
from .test_trial_ranking import data
from collect import Invalid


def decision(first, later):
    return {cpu: [first, *later] for cpu in study.CPUS}


class WholeSubmission(TestCase):
    def test_multiple_clocks_share_the_same_votes_and_first_measured_inputs(self):
        specs, _ = data()
        cells = {(i, 1): decision(AC, [AC, AC]) for i in range(8)}
        cells[4, 1] = decision(TLE, [TLE, TLE])
        cells[4, 1]["cpu0"][0] = AC
        clocks = ("raw", "joint", "projected")
        arms = {arm: dict(timings={s["label"]: [dict(estimates=[1_000_000, 1_000_001])
                                                 for _ in study.CPUS] for s in specs}) for arm in clocks}
        arms["projected"]["timings"]["gcc-a/32"][0]["estimates"] = [1_000_001, 1]
        panels = dict(p=dict(arms=arms))
        rows = study.compare(specs, cells, panels, (1,), {}, arms=clocks)
        report = study.outcomes(rows, arms=clocks)
        self.assertEqual((report["grids"], report["stable"], report["separated"]), (1, 1, 1))
        expected = {"cpu0", "cpu2", *(f"{arm}_{cpu}" for arm in clocks for cpu in study.CPUS)}
        self.assertEqual(report["readings"].keys(), expected)
        for key, reading in report["readings"].items():
            hit = int(key in ("cpu2", "projected_cpu0"))
            self.assertEqual((reading["n"], reading["correct"], reading["all_four"], reading["separated"]),
                             (4, 3 + hit, hit, hit))
        with self.assertRaisesRegex(Invalid, "duplicate submission grid"):
            study.outcomes(rows + rows, arms=clocks)

    def test_uncertain_case_does_not_rescue_a_certain_timeout(self):
        accepted = decision(TLE, [AC, AC])
        split = decision(AC, [AC, TLE])
        failed = decision(AC, [TLE, TLE])
        self.assertEqual(study.reference([accepted, accepted]), AC)
        self.assertIsNone(study.reference([split, accepted]))
        # Arbitrarily pairing votes across different inputs could turn
        # two unresolved cases into an apparently unanimous timeout.
        self.assertIsNone(study.reference([split, decision(AC, [TLE, AC])]))
        self.assertEqual(study.reference([failed, split]), TLE)

    def test_one_slow_case_and_exact_limit(self):
        specs, _ = data()
        cells = {(i, ms): decision(AC, [AC, AC]) for i in range(8) for ms in (1, 2)}
        cells[4, 1] = decision(TLE, [TLE, TLE])
        cells[4, 1]["cpu2"][0] = AC
        cells[7, 2] = decision(AC, [AC, TLE])
        arms = {arm: dict(timings={s["label"]: [dict(estimates=[1_000_000, 8_000_000])
                                                 for _ in study.CPUS] for s in specs})
                for arm in study.ARMS}
        arms["plus"]["timings"]["gcc-a/32"][0]["estimates"] = [1_000_001, 1]
        arms["installed"]["timings"]["gcc-b/8"][1]["estimates"][0] += 1
        panels = dict(p=dict(arms=arms))
        rows = study.compare(specs, cells, panels, (1, 2), {})
        self.assertEqual(rows[0]["inputs"], 2)
        self.assertEqual(rows[0]["passed"]["plus_cpu0"], ["gcc-b", "rust-a", "rust-b"])
        self.assertEqual(len(rows[1]["passed"]["plus_cpu0"]), 4)
        result = dict(authority="diagnostic_only", installed="old", candidate="new",
                      batches=dict(one=dict(submissions=rows, registered_inputs={"p": 4, "omitted": 2})))
        report = study.summarize(result)
        self.assertEqual(report["input_coverage"],
                         {"p": dict(registered=4, eligible=2), "omitted": dict(registered=2, eligible=0)})
        self.assertEqual((report["grids"], report["stable"], report["separated"]), (2, 1, 1))
        s = report["readings"]
        self.assertEqual(s["plus_cpu0"]["peak_bounds"], dict(n=1, ordered=1, maximum=1, monotone=1))
        self.assertEqual(s["plus_cpu2"]["peak_bounds"]["ordered"], 0)
        self.assertEqual(s["cpu0"]["peak_bounds"]["n"], 0)
        self.assertEqual(s["plus_cpu0"]["correct"], s["cpu0"]["correct"])
        self.assertEqual(s["plus_cpu2"]["correct"], s["cpu2"]["correct"])
        self.assertEqual((s["cpu0"]["n"], s["cpu0"]["correct"], s["cpu0"]["separated"]), (7, 7, 1))
        self.assertEqual((s["cpu2"]["missed_timeouts"], s["cpu2"]["all_four"]), (1, 0))
        self.assertEqual((s["installed_cpu2"]["false_timeouts"], s["installed_cpu2"]["correct"]), (1, 5))
        result["batches"]["two"] = result["batches"]["one"]
        with self.assertRaisesRegex(Invalid, "duplicate submission grid"):
            study.summarize(result)
        cells.pop((0, 2))
        with self.assertRaisesRegex(Invalid, "incomplete submission votes"):
            study.compare(specs, cells, panels, (1, 2), {})

    def test_a_submission_cannot_change_binary_between_inputs(self):
        specs, _ = data()
        specs[4]["binary_sha256"] += "2"
        with self.assertRaisesRegex(Invalid, "changed executable"):
            study.compare(specs, {}, {}, (1,), {})

    def test_partial_clocks_preserve_votes_but_exclude_native_peak_bounds(self):
        specs, clocks = data()
        clocks["p", "rust-a/8"][1]["worker"] = 160
        cells = {}
        for i, spec in enumerate(specs):
            status = AC if spec["method"] == "a" else TLE
            cells[i, 1] = decision(status, [status, status])
        times = {s["label"]: [dict(estimates=[1]) for _ in study.CPUS] for s in specs}
        panels = dict(p=dict(arms={arm: dict(timings=times) for arm in study.ARMS}))
        row, = study.compare(specs, cells, panels, (1,), clocks)
        self.assertEqual(row["bounds"]["cpu0"], [120, 160])
        self.assertEqual(row["bounds"]["cpu2"], [160, 160])
        # Even a missing non-peak input makes the complete peak unknown.
        del clocks["p", "gcc-b/8"]
        sparse, = study.compare(specs, cells, panels, (1,), clocks)
        self.assertEqual(sparse["passed"], row["passed"])
        self.assertEqual(sparse["bounds"].keys(), set(study.READINGS) - set(study.CPUS))

    def test_one_clock_for_all_four_builds_across_batches(self):
        # The first two scale intervals touch at 1/2. The second and
        # third require different cutoffs at the same deadline. The
        # last two have tied and inverted peaks respectively.
        grids = [(1, (1, 4, 2, 3)), (2, (2, 5, 3, 4)), (2, (3, 6, 4, 5)),
                 (3, (2, 4, 3, 6)), (2, (1, 4, 3, 3)), (3, (2, 6, 5, 3))]
        wanted = (True, False, True, False)
        batches = {}
        for n, (ms, peaks) in enumerate(grids):
            specs, _ = data()
            problem = f"p{n}"
            times, cells = {}, {}
            for i, spec in enumerate(specs):
                spec["problem"] = problem
                sample, build = divmod(i, 4)
                status = AC if sample == 0 or wanted[build] else TLE
                cells[i, ms] = decision(status, [status, status])
                ns = peaks[build] * 1_000_000 if sample == build % 2 else 1
                times[spec["label"]] = [dict(estimates=[ns]) for _ in study.CPUS]
            panels = {problem: dict(arms={arm: dict(timings=times) for arm in study.ARMS})}
            rows = study.compare(specs, cells, panels, (ms,), {})
            batches[problem] = dict(submissions=rows, registered_inputs={problem: 2})
        report = study.summarize(dict(authority="diagnostic_only", installed="old",
                                      candidate="new", batches=batches))

        # Enumerate full passing sets under all relevant common rates
        # and all nondecreasing assignments to the six distinct costs.
        def score(times):
            return sum(tuple(times[x - 1] <= ms for x in peaks) == wanted for ms, peaks in grids)

        rates = {Fraction(ms, x) for ms, peaks in grids for x in peaks}
        best = max(score([x * rate for x in range(1, 7)]) for rate in rates)
        monotone = max(map(score, combinations_with_replacement(range(1, 5), 6)))
        self.assertEqual((best, monotone), (2, 3))
        self.assertEqual(report["readings"]["plus_cpu0"]["peak_bounds"],
                         dict(n=6, ordered=4, maximum=best, monotone=monotone))
