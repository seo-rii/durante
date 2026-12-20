"""Check that a cheaper individual run cannot advance a client by itself."""
from unittest import TestCase

from . import trial_translation_cost as study
from collect import Invalid


class TranslationCost(TestCase):
    def test_each_comparison_needs_two_cpu_gains_and_a_paired_gain(self):
        report = study.score()
        self.assertEqual(report["compiler"]["launches"], 3600)
        self.assertEqual(report["scan"]["launches"], 3456)
        self.assertEqual(report["restore"]["launches"], 3456)
        self.assertEqual(report["compact"]["launches"], 3456)
        compact = report["compact"]["comparisons"]["cpct"]
        self.assertEqual(compact["faster"], 41)
        self.assertAlmostEqual(compact["ratio"], (81_279_721 + 89_403_016) / (81_477_691 + 88_068_154))
        self.assertLess(compact["ratios"]["0"], 1)
        self.assertGreater(compact["ratios"]["2"], 1)
        self.assertLess(compact["interval"][0], 1)
        self.assertGreater(compact["interval"][1], 1)
        restore = report["restore"]["comparisons"]["pops"]
        self.assertEqual(restore["faster"], 29)
        self.assertAlmostEqual(restore["ratio"], (85_184_870 + 84_086_349) / (84_026_134 + 84_860_046))
        self.assertGreater(restore["ratios"]["0"], 1)
        self.assertLess(restore["ratios"]["2"], 1)
        self.assertFalse(any(v["advance"] for panel in report.values() for v in panel["comparisons"].values()))
        scans = report["scan"]["comparisons"]["scan"]
        self.assertEqual(scans["faster"], 55)
        self.assertAlmostEqual(scans["ratio"], (84_633_660 + 84_544_487) / (84_908_012 + 84_931_538))
        self.assertLess(scans["interval"][0], 1)
        self.assertGreater(scans["interval"][1], 1)
        self.assertAlmostEqual(report["compiler"]["comparisons"]["opt2"]["ratio"],
                               (34_625_547 + 34_639_258) / (35_216_219 + 34_678_870))

    def test_case_order_and_positive_integral_microseconds_are_required(self):
        for panel in study.inputs():
            rows = list(panel["observations"].values())[-1]
            for key, value in (("case", rows[1]["case"]), ("order", rows[1]["order"]),
                               ("cpu_ns", [True] * len(rows[0]["order"]))):
                with self.subTest(study=panel["study"], key=key):
                    old, rows[0][key] = rows[0][key], value
                    with self.assertRaisesRegex(Invalid, "order"):
                        study.summarize(panel)
                    rows[0][key] = old
