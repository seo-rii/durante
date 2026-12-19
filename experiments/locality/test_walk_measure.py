"""Test the shared four-build schedule separately from the pinned measurements."""
from collections import Counter, defaultdict
from itertools import pairwise, permutations, product
from unittest import TestCase
from unittest.mock import Mock, patch

from . import (border, bundles, closure, digits, echo, frontier, islands, lead, lookup, pitch,
               products, range_min, ranking, relay, scan, streak, unroll, walk_measure)
from collect import Invalid


class Schedule(TestCase):
    def test_timer_limits_and_cleanup_on_error(self):
        for timeout in (0.009, 5.001, 20):
            with self.assertRaisesRegex(ValueError, "timer"):
                walk_measure.benchmark.measure("n", None, "native", None, {}, False,
                                               timer="timer", timeout=timeout)
        libc = Mock()
        libc.prctl.return_value = 0
        helper = walk_measure.benchmark.overhead
        with patch.object(helper, "own_subreaper", return_value=(libc, 1)), \
                patch.object(helper, "cleanup_orphans", return_value=True) as cleanup:
            with self.assertRaisesRegex(RuntimeError, "capture"):
                with walk_measure.timer_owner():
                    raise RuntimeError("failed capture")
            cleanup.assert_called_once_with()
            libc.prctl.assert_called_once_with(36, 1, 0, 0, 0)

    def test_invalid_schedule(self):
        for builds, samples in [(("a", "b"), [(1,)]), ("abcc", [(1,)]),
                                ("abcd", []), ("abcd", [(0, "a"), ("0", "a")])]:
            with self.assertRaises(Invalid):
                walk_measure.four_build_schedule(0, builds, samples)
        with self.assertRaises(Invalid):
            lookup.schedule(-1)

    def test_each_short_panel_rotates_through_all_eight_rounds(self):
        samples = [(9,), (12,), (48,)]
        builds = ("A", "B", "C", "D")
        for legacy in (False, True):
            order = walk_measure.four_build_schedule(0, builds, samples, legacy_order=legacy)
            start = [name.split("/")[1] for name, arm in order if arm == "native"][::12]
            self.assertCountEqual(start[:3], ["9", "12", "48"])
            remaining = [start[0]] * 5 if legacy else start[:3] + start[:2]
            self.assertEqual(start[3:], remaining)

    def test_positions_neighbors_and_arms(self):
        for module, expected in [(border, 96), (digits, 72), (ranking, 96), (islands, 48), (range_min, 48),
                                 (bundles, 48), (closure, 48), (echo, 48),
                                 (frontier, 72), (lead, 96), (lookup, 120), (pitch, 96), (products, 96),
                                 (relay, 96), (scan, 96), (streak, 84), (unroll, 48)]:
            with self.subTest(study=module.__name__):
                self.check_schedule(module, expected)

    def check_schedule(self, module, n):
        builds, labels = module.BUILDS, list(module.labels())
        self.assertEqual(len(labels), n)
        self.assertEqual(len(set(labels)), n)
        schedules = []
        for cpu in walk_measure.CPUS:
            schedule = module.schedule(cpu)
            self.assertEqual(len(schedule), n * 12)
            native, first, second = schedule[:8*n], schedule[8*n:10*n], schedule[10*n:]
            schedules.append((native, first, second))
            self.assertEqual(Counter(native), {(q, "native"): 8 for q in labels})
            groups = defaultdict(list)
            for i in range(0, len(native), 4):
                names, inputs = zip(*(q.split("/", 1) for q, _ in native[i:i+4]))
                self.assertEqual(len(set(inputs)), 1)
                self.assertCountEqual(names, builds)
                groups[inputs[0]].append(names)
            for rows in groups.values():
                for column in zip(*rows, strict=True):
                    self.assertEqual(Counter(column), {b: 2 for b in builds})
                self.assertEqual(Counter(p for row in rows for p in pairwise(row)),
                                 {p: 2 for p in permutations(builds, 2)})
            for batch in (first, second):
                self.assertCountEqual(batch, product(labels, module.STUDY.clients))
                for (a, _), (b, _) in zip(batch[::2], batch[1::2], strict=True):
                    self.assertEqual(a, b)
            self.assertCountEqual(first[::2] + second[::2], product(labels, module.STUDY.clients))
        for forward, reverse in zip(*schedules, strict=True):
            self.assertEqual(forward[::-1], reverse)
