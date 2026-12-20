"""Check the proposed correction independently of receipt selection or timing results."""
from fractions import Fraction
from itertools import product
from unittest import TestCase

from . import change_pressure as candidate, default_model as model, worker_clock
from collect import Invalid


class ChangePressure(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = model.read_model()

    def test_exact_rational_charge_and_saturation(self):
        price = Fraction(self.frozen["prices"]["changes"], self.frozen["ticks_per_ns"])
        for h, r in product((1, 3, 10, 12, 123, 2**64 - 1), (1, 63, 64, 65, 2**32 + 1, 2**64 - 1)):
            for c in {0, 1, h // 3, h // 3 + 1, h}:
                a = min(2**64 - 1, 3 * r)
                b = max(h, a)
                x = dict(blocks=b, branch_pairs=h, changes=c, addresses=a, regions=r)
                value = candidate.adjustment(x, self.frozen)
                extra = 2 * c * price * min(1, Fraction(3*c, h))**4 * Fraction(r, r + 64)**2 * Fraction(a, b)
                self.assertIs(type(value), int)
                self.assertEqual(value, int(extra))
                self.assertLessEqual(value, 2 * c * price)

    def test_rejected_or_absent_signals(self):
        valid = dict(blocks=10, branch_pairs=8, changes=3, addresses=7, regions=4)
        for key in valid:
            for bad in (False, None, -1, 1.0, 2**64):
                with self.subTest(key=key, value=bad), self.assertRaises(Invalid):
                    candidate.adjustment(dict(valid, **{key: bad}), self.frozen)
        for bad in (dict(branch_pairs=11), dict(changes=9), dict(addresses=11), dict(regions=8)):
            with self.assertRaises(Invalid):
                candidate.adjustment(dict(valid, **bad), self.frozen)
        for absent in (dict(changes=0), dict(changes=0, branch_pairs=0), dict(regions=0),
                       dict(addresses=0, regions=0), dict.fromkeys(valid, 0)):
            self.assertEqual(candidate.adjustment(dict(valid, **absent), self.frozen), 0)

    def test_one_rule_uses_net_changes_and_preserves_the_worker_rounding(self):
        raw = dict(blocks=300, branch_pairs=210, changes=70, addresses=259, regions=157,
                   instructions=400000, periodic_changes=21, excess_x4=0, pressure_x128=13,
                   divides=0, serial_far=0, serial_near=0, parallel_far=0, parallel_near=0)
        work = model.terms(raw)
        self.assertEqual(work["changes"], 49)
        ns = 3_421_456
        expected = worker_clock.WORKER(ns, work, self.frozen) + candidate.adjustment(work, self.frozen)
        self.assertGreater(expected, worker_clock.WORKER(ns, work, self.frozen))
        for fields in (dict(), dict(case="any", language="other", cpu_ns=1, limit_ms=17)):
            self.assertEqual(candidate.project(ns, dict(work, **fields), self.frozen), expected)
        quiet = model.terms(dict(raw, periodic_changes=70))
        self.assertEqual(candidate.project(ns, quiet, self.frozen), worker_clock.WORKER(ns, quiet, self.frozen))
