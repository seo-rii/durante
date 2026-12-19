"""Check relative timing on synthetic inputs with two native acquisitions."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from experiments.locality import contest, default_model, independent, orders, parallel, peer, revision, transfer_limits


def sample(name, first, second=None, *, problem="a", stdin="u"):
    def readings(value):
        return [value] * 7 if isinstance(value, int) else list(value)

    return dict(case=name, problem=problem, input_sha256=stdin, gce_samples_ns=readings(first),
                peer_samples_ns=readings(first if second is None else second))


class Ordering(TestCase):
    def test_all_pairs_within_interleaved_groups_in_either_order(self):
        rows = [sample("slow", 30), sample("other-fast", 100, problem="b"),
                sample("unpaired", 50, stdin="v"), sample("fast", 10),
                sample("other-slow", 200, problem="b"), sample("middle", 20)]
        estimates = [31, 205, 45, 9, 105, 19]
        # All three pairs in (a, u) agree. The only pair in (b, u) is reversed.
        expected = dict(pairs=4, primary_correct=3, repeat_correct=3,
                        stable=4, stable_correct=3, predicted_ties=0)
        self.assertEqual(orders.ordering(rows, estimates), expected)
        self.assertEqual(orders.ordering(rows[::-1], estimates[::-1]), expected)

    def test_disjoint_ranges_must_agree_across_boots(self):
        rows = [sample("left", 1, 5), sample("right", 4, 2)]
        self.assertEqual(orders.ordering(rows, [3, 4]),
                         dict(pairs=1, primary_correct=1, repeat_correct=0,
                              stable=0, stable_correct=0, predicted_ties=0))

    def test_touching_or_overlapping_ranges_still_use_medians(self):
        for values in ([3, 1, 1, 1, 1, 1, 1], [9, 1, 2, 9, 2, 9, 1]):
            for left in (sample("left", values, 1), sample("left", 1, values)):
                with self.subTest(left=left):
                    self.assertEqual(orders.ordering([left, sample("right", 3)], [1, 2]),
                                     dict(pairs=1, primary_correct=1, repeat_correct=1,
                                          stable=0, stable_correct=0, predicted_ties=0))

    def test_predicted_ties_never_count_as_correct(self):
        rows = [sample("fast", 1), sample("slow", 5),
                sample("same-a", 3, stdin="v"), sample("same-b", 3, stdin="v")]
        self.assertEqual(orders.ordering(rows, [2, 2, 3, 3]),
                         dict(pairs=2, primary_correct=0, repeat_correct=0,
                              stable=1, stable_correct=0, predicted_ties=2))

    def test_reject_mismatched_prediction_count(self):
        for estimates in ([1], [1, 2, 3]):
            with self.subTest(estimates=estimates), self.assertRaises(ValueError):
                orders.ordering([sample("a", 1), sample("b", 2)], estimates)


class Registered(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(orders.ARCHIVE)
        cls.rows = orders.validate(cls.data)

    def test_one_execution_per_implementation_and_input(self):
        self.assertEqual(default_model.fingerprint(self.data),
                         "fd337a49212f36d5f30e74c20e02af08b129016fd4d34010bc5f0de081a440e6")
        self.assertEqual(len(self.rows), 24)
        for key, num, count in (("binary_sha256", 12, 2), ("input_sha256", 8, 3), ("source_sha256", 4, 6)):
            self.assertEqual(Counter(Counter(r[key] for r in self.rows).values()), {count: num})
        for row in self.rows:
            for key in ("gce_samples_ns", "peer_samples_ns"):
                self.assertEqual(len(row[key]), 7)
                self.assertTrue(all(type(x) is int and x > 0 and x % 1000 == 0 for x in row[key]))
        order = orders.ordering(self.rows, [1] * 24)
        self.assertEqual((order["pairs"], order["stable"]), (24, 22))

    def test_registrations_and_observations_are_disjoint_from_previous_panels(self):
        known = [*default_model.training()[1], *independent.load(default_model.HERE / "independent105.jsonl")[1],
                 *parallel.load(), *contest.read(), *transfer_limits.validate(revision.read(transfer_limits.ARCHIVE)),
                 *peer.validate(revision.read(peer.ARCHIVE))]
        # Check every recorded hash. Some historical inputs have no source digest.
        for field in ("binary_sha256", "input_sha256", "source_sha256"):
            self.assertTrue({r[field] for r in self.rows}.isdisjoint(r.get(field) for r in known), field)
        self.assertEqual({r["problem"] for r in self.rows} - orders.NEW, {"string_matching", "range_distinct"})

    def test_measurement_cannot_be_reattached_to_a_different_run(self):
        for key in ("reference", "measured"):
            data = deepcopy(self.data)
            data[key][0]["input_sha256"] = data[key][3]["input_sha256"]
            with self.subTest(key=key), self.assertRaises(ValueError):
                orders.validate(data)
        for key, value in (("meta", dict(self.data["meta"], clock=1)), ("cpu", False),
                           ("measured", self.data["measured"][:-1])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                orders.validate(self.data | {key: value})
