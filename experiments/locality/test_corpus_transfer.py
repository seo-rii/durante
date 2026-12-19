"""Protect the fresh input split and the four-way comparison."""
from copy import deepcopy
from unittest import TestCase

from experiments.locality import corpus_transfer as panel, revision, transfer


class CorpusTransfer(TestCase):
    def test_registered_inputs_are_new_even_without_the_elf(self):
        rows = revision.read(panel.ARCHIVE)["reference"]
        prior = panel.prior_pairs()
        self.assertEqual((len(prior), len({s for _, s in prior})), (1810, 1536))
        panel.check_coverage(rows, prior)
        # The panel was first measured on the client before spacing changed.
        first_capture = transfer.prior_capture(panel)
        self.assertEqual(first_capture["reference"], rows)
        self.assertEqual(first_capture["meta"]["source"], transfer.BEFORE_SPACING)
        first = rows[0]
        old_input = next(s for b, s in prior if b != first["binary_sha256"])
        for label, change in [
            ("reused corpus input", dict(input_sha256=old_input)),
            ("reused corpus input", dict(input_sha256=rows[-1]["input_sha256"])),
            ("different corpus design", dict(variant=first["variant"] % 5 + 1)),
            ("different corpus solvers", dict(source_sha256="0" * 64)),
            ("different corpus solvers", dict(binary_sha256="1" * 64)),
            ("incomplete Milan sample", dict(gce_samples_ns=first["gce_samples_ns"][:-1])),
        ]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, label):
                edited = deepcopy(rows)
                edited[0].update(change)
                panel.check_coverage(edited, prior)
        with self.assertRaisesRegex(ValueError, "different corpus registration"):
            panel.inputs(rows[::-1], None)

    def test_relative_margin_and_adjacent_size_ranking(self):
        rows, estimates = [], []
        for seed in range(4):
            # The 10 ms size is always within 30%, with both inclusive
            # endpoints represented. All four large cases miss by 1 ns.
            for variant, estimate in ((1, (7 if seed == 0 else 13) * 1_000_000), (2, 13_999_999)):
                rows.append(dict(panel=str(seed), binary_sha256="a", variant=variant, language="CPP20",
                                 problem="foo", gce_samples_ns=[variant * 10_000_000] * 7))
                estimates.append(estimate)
        scores = panel.comparisons(rows, estimates)
        self.assertEqual(scores["groups_by_seeds_within_30pct"], [1, 0, 0, 0, 1])
        self.assertEqual(scores["by_problem"]["foo"]["within_30pct"], 4)
        self.assertEqual(scores["by_language"]["CPP20"]["within_30pct_or_10ms"], 8)
        self.assertEqual(scores["scaling"]["stable_order"], 4)
        self.assertEqual(scores["scaling"]["correct_order"], 4)
        self.assertEqual(scores["hypothetical_10pct_limits"],
                         dict(stable_inputs=8, false_pass=5, false_timeout=3, both_correct=0))
        with self.assertRaises(ValueError):
            panel.comparisons(rows, estimates[:-1])
