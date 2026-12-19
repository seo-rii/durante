"""Coverage uses distinct CPU decisions, even with alternate output oracles."""
from unittest import TestCase

from experiments.locality import contest, cutoff_replay, limit_coverage, revision, worker_replay
from experiments.locality.contest import AC, TLE, WA


def evaluate(votes, estimate, primary=(10_000_000,), peer=(10_000_000,)):
    row = dict(binary_sha256="program", input_sha256="input", limits=[],
               gce_samples_ns=primary, peer_samples_ns=peer)
    cells = []
    for i, (ms, status) in enumerate(votes):
        test = dict(cell=str(i), limit_ms=ms)
        row["limits"].append(test)
        cells.append(dict(test, native={status: 6}, predicted_ns=estimate))
    return contest.distinct_limits([row], cells, coverage=True)["coverage"]


class LimitCoverage(TestCase):
    def test_merge_ids_and_output_oracles_before_filtering(self):
        report = evaluate([(9, TLE), (10, WA), (10, TLE), (11, AC), (11, WA)], 11_000_000)
        self.assertEqual(report["limits"], dict(unanimous=2, timeouts=1, split=1, pairs=1, two_sided=1))
        self.assertEqual(report["near_prediction"]["10"],
                         dict(unanimous=1, timeouts=0, split=1, pairs=1, two_sided=0))
        self.assertEqual(report["timing"]["10"], dict(within=1, implied=1))
        self.assertEqual(report["both_medians_match"], 2)

    def test_integer_ns_above_a_timeout_and_tie_at_a_finish(self):
        # Passing both deadlines requires a time in [9,000,001, 11,000,000].
        votes = [(9, TLE), (11, AC)]
        for peer, implied in (((10_000_001,), 1), ((10_000_002,), 0), ((9_999_999, 10_000_000), 0)):
            report = evaluate(votes, 10_000_000, peer=peer)
            self.assertEqual(report["timing"]["10"], dict(within=1, implied=implied))
        self.assertEqual(evaluate(votes, 11_000_001)["timing"]["10"], dict(within=0, implied=1))

    def test_nearness_uses_limit_while_timing_uses_both_medians(self):
        votes = [(10, TLE)]
        report = evaluate(votes, 11_000_001, primary=(11_000_000,), peer=(11_000_000,))
        self.assertEqual(report["near_prediction"]["10"]["pairs"], 0)
        self.assertEqual(report["near_native"]["10"]["pairs"], 1)
        self.assertEqual(report["timing"]["10"], dict(within=1, implied=0))
        other = evaluate(votes, 10_000_000, peer=(11_000_000, 11_000_001))
        self.assertEqual(other["near_native"]["10"]["pairs"], 0)
        self.assertEqual(other["near_native"]["20"]["pairs"], 1)
        self.assertEqual(other["both_medians_match"], 0)  # First native median ties the limit.

    def test_one_sided_split_and_inconsistent_labels_never_imply_accuracy(self):
        for kind, votes in (("finish_only", [(11, WA)]), ("timeout_only", [(9, TLE)]),
                            ("split_only", [(10, TLE), (10, AC)]), ("contradictory", [(9, AC), (11, TLE)])):
            report = evaluate(votes, 10_000_000)
            self.assertEqual(report[kind], 1)
            self.assertEqual(report["limits"]["pairs"], int(kind != "split_only"))
            self.assertEqual(report["timing"]["30"], dict(within=1, implied=0))

    def test_require_matched_positive_clocks_and_merged_votes(self):
        with self.assertRaises(ValueError):
            evaluate([(10, AC)], 10_000_000, peer=())
        pair = ("a", "b")
        row = dict(binary_sha256="a", input_sha256="b")
        for outcomes in (set(), {1}, {AC}):
            with self.assertRaises(ValueError):
                limit_coverage.score([row], {(pair, 1): outcomes}, {pair: 1})
        with self.assertRaises(ValueError):
            limit_coverage.score([row], {(pair, 1): {False}}, {("a", "c"): 1})

    def test_first_verified_worker_estimate_per_pair(self):
        initial = worker_replay.score(revision.read(worker_replay.ARCHIVE))
        later = {}
        for name, panel in (("cutoff_worker", cutoff_replay.panel),
                            ("recombined_worker", cutoff_replay.recombined_limits)):
            direct, first, *_ = cutoff_replay.archives(panel)
            later[name] = cutoff_replay.score(revision.read(direct), revision.read(first), source=panel)
        c = cutoff_replay.combined_worker(initial["deadlines"], later)["coverage"]
        self.assertEqual((c["pairs"], c["split_only"], c["finish_only"], c["timeout_only"],
                          c["contradictory"]), (255, 1, 110, 32, 0))
        self.assertEqual(c["limits"], dict(unanimous=624, timeouts=249, split=12, pairs=254, two_sided=112))
        self.assertEqual((c["native_pairs"], c["both_medians_match"]), (165, 392))
        self.assertEqual(c["native_limits"], dict(unanimous=392, timeouts=168, split=11, pairs=165, two_sided=71))
        for label, predicted, native, timing in (
                ("10", (38, 20, 10, 34, 1), (25, 13, 11, 24, 1), (117, 1)),
                ("20", (95, 44, 12, 79, 8), (66, 27, 11, 54, 6), (159, 6)),
                ("30", (182, 78, 12, 123, 40), (108, 46, 11, 69, 22), (162, 26))):
            for key, expected in (("near_prediction", predicted), ("near_native", native)):
                self.assertEqual(tuple(c[key][label][field] for field in
                                       ("unanimous", "timeouts", "split", "pairs", "two_sided")), expected)
            self.assertEqual(c["timing"][label], dict(within=timing[0], implied=timing[1]))
