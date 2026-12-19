"""Replay the first-write experiment without building or executing a client."""
from collections import Counter
from copy import deepcopy
from itertools import product
from statistics import median
from unittest import TestCase

from . import benchmark, revision, sweeps, sweeps_clock as clock, walk_measure as trial
from collect import Invalid


class SweepsClock(TestCase):
    def test_schedule_balances_layout_and_compute_order(self):
        labels = clock.STUDY.labels()
        self.assertEqual(len(set(labels)), 16)
        for cpu in trial.CPUS:
            rows = clock.STUDY.schedule(cpu)
            native, first, second = rows[:128], rows[128:160], rows[160:]
            self.assertEqual(len(rows), 192)
            for position in range(4):
                self.assertCountEqual(native[position::4], [(k, "native") for k in labels] * 2)
            for i in range(0, len(native), 4):
                self.assertEqual(len({k.rsplit("/", 2)[0] for k, _ in native[i:i+4]}), 1)
            self.assertEqual(first, second[::-1])
            self.assertCountEqual(first, product(labels, ("base", "plus")))
            for (left, a), (right, b) in zip(first[::2], first[1::2], strict=True):
                self.assertEqual(left, right)
                self.assertNotEqual(a, b)
        self.assertEqual(clock.STUDY.schedule(0)[:128], clock.STUDY.schedule(2)[:128][::-1])
        with self.assertRaises(Invalid):
            clock.STUDY.schedule(1)

    def test_pinned_oracles(self):
        plan = clock.STUDY.plan()
        self.assertEqual(set(plan["builds"]), {"sweeps"})
        self.assertEqual(plan["comparisons"], sweeps.comparisons())
        samples = {}
        for args in sweeps.SAMPLES:
            stdin, stdout, count = sweeps.fixture(*args)
            samples[sweeps.label(*args)] = dict(stdin=benchmark.sha(stdin), stdout=benchmark.sha(stdout),
                                                size=4, instructions=count)
        self.assertEqual(plan["samples"], samples)
        for run in revision.read(clock.ARCHIVE):
            measured = Counter()
            for row in run["rows"]:
                if row["arm"] == "native":
                    continue
                measured[row["case"]] += 1
                self.assertEqual([row[k] for k in ("stos_bytes", "movs_bytes", "stos_entries", "movs_entries")],
                                 [0] * 4)
            self.assertEqual(measured, dict.fromkeys(clock.STUDY.labels(), 4))

    def test_frozen_time_differences(self):
        result = clock.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 384))
        self.assertEqual(set(result["arms"]), {"base", "plus"})
        # Disjoint minus repeat in ns. Record the observed loss of separation
        # in these two clients, without setting a target for future clients.
        expected = [
            (4_758_500, 5_159_000, 1_204_672), (3_668_000, 5_256_000, 0),
            (2_255_500, 4_801_500, 1_153_412), (2_379_000, 4_675_500, 146_556),
            (14_413_500, 22_538_500, 3_251_234), (14_952_000, 22_887_500, 524_429),
            (17_059_500, 22_306_000, 2_540_695), (15_873_000, 22_276_000, 618_395),
        ]
        estimates = {}
        for arm in result["arms"].values():
            timings = arm["timings"]
            for axis, pairs in sweeps.comparisons().items():
                self.assertEqual(arm[axis]["pairs"], [("sweeps/" + x, "sweeps/" + y) for x, y in pairs])
            for name, pair in timings.items():
                value = estimates.setdefault(name, pair[0]["estimates"][0])
                for row in pair:
                    self.assertEqual(row["estimates"], [value, value])
                    self.assertEqual(len(row["references"]), 8)
                    if name.endswith("/extra"):
                        self.assertEqual(row["first"]["load_delay_x4"], 0)
            for (a, b), gaps in zip(arm["layouts"]["pairs"], expected, strict=True):
                cpu = [median(y["references"]) - median(x["references"])
                       for x, y in zip(timings[a], timings[b], strict=True)]
                self.assertEqual((*cpu, estimates[b] - estimates[a]), gaps)

    def test_wrong_measurements_even_before_hash_check(self):
        original = revision.read(clock.ARCHIVE)[0]
        plan, model = clock.STUDY.plan(), trial.model.read_model()
        for field, value in (("instructions", 1), ("movs_bytes", 1), ("stos_bytes", 1),
                             ("stdout_sha256", "0" * 64), ("arm", "native")):
            bad = deepcopy(original)
            bad["rows"][-1][field] = value
            with self.subTest(field=field), self.assertRaises(Invalid):
                clock.STUDY.checked(bad, 0, plan, model)
