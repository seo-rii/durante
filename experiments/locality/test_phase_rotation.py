"""Check rotation-invariant sums and the complete paired crossover."""
from collections import Counter
from struct import pack
from unittest import TestCase

from experiments.locality import phase_rotation as study, revision


class Rotations(TestCase):
    def test_cycles_and_expected_answers(self):
        self.assertTrue(set(study.PILOT).isdisjoint(study.EXTRA))
        cases = list(study.cases())
        self.assertEqual(len(cases), 240)
        self.assertEqual(study.model.fingerprint(cases),
                         "e9692b929a6b8b4ce881605f91232526d7376a3a0be264a49634fd0677b1aa5c")
        for size in study.LENGTHS:
            group = [s for s in cases if s["length"] == size]
            self.assertEqual(len({s["input_sha256"] for s in group}), study.ROTATIONS)
            data = study.cycle(size)
            self.assertEqual(len(data), size)
            left, right = data[:size // 2], data[size // 2:]
            self.assertEqual(left[4:], left[:-4])
            self.assertNotEqual(left, right)
            self.assertEqual(Counter(left), Counter(right))
            repetitions, remainder = divmod(group[0]["visits"], size)
            self.assertGreater(repetitions, 1)
            self.assertEqual(remainder, 0)
            totals = [repetitions * sum(v for v in data if v & mask == bit)
                      for mask in (2, 4) for bit in (0, mask)]
            expected = study.benchmark.sha(pack("<4Q", *totals))
            self.assertEqual({s["expected_sha256"] for s in group}, {expected})
            self.assertEqual({s["instructions"] for s in group}, {14 * size * repetitions + 29})
            for j in range(study.ROTATIONS):
                offset = j * size // study.ROTATIONS
                self.assertEqual(study.rotated(size, j), (data + data)[offset:offset + size])

    def test_span_uses_median_and_both_extremes(self):
        self.assertEqual(study.span([5, 20, 10, 40]), 233.33333)
        self.assertEqual(study.span([17] * study.ROTATIONS), 0)

    def test_real_crossover(self):
        data = revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data), "e09d557a449ebad97491f56199105123972fcc937e1fc331085241af83f18c96")
        report = study.score(data)
        self.assertEqual(report["launches"], 4320)
        self.assertEqual(report["inputs"], 240)
        for key in ("before", "current", "native"):
            independent = []
            for size in study.LENGTHS:
                times = sorted(r[key + "_ns"] for r in report["cases"] if r["length"] == size)
                self.assertEqual(len(times), 12)
                independent.append(round(200 * (times[-1] - times[0]) / (times[5] + times[6]), 5))
            self.assertEqual(report["span_pct"][key], independent)
            self.assertEqual(report["worst_span_pct"][key], max(independent))
            self.assertEqual(report["extra_worst"][key], max(independent[len(study.PILOT):]))
        self.assertEqual(report["pilot_worst"], dict(before=165.85144, current=14.31341, native=5.36041))
        self.assertEqual(report["extra_worst"], dict(before=38.88875, current=27.08808, native=10.73194))
        # The added lengths already meet 30% throughout. Some rotations still widen the span.
        for lengths, reduced, before, current in ((study.PILOT, 8, 76, 108), (study.EXTRA, 6, 132, 132)):
            group = [r for r in report["cases"] if r["length"] in lengths]
            spans = report["span_pct"]
            self.assertEqual(sum(spans["before"][i] > spans["current"][i]
                                 for i, n in enumerate(study.LENGTHS) if n in lengths), reduced)
            for key, expected in (("before_ns", before), ("current_ns", current)):
                self.assertEqual(sum(10 * abs(r[key] - r["native_ns"]) <= 3 * r["native_ns"]
                                     for r in group), expected)
        data["rows"][0]["case"] = "unexpected"
        with self.assertRaises(ValueError):
            study.score(data)
