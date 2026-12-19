"""Repeated native measurements on the same request, across VM boots."""
import copy
from hashlib import sha256
from unittest import TestCase

from experiments.locality import peer, revision, validation


class Peer(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(peer.ARCHIVE)
        cls.rows = peer.validate(cls.data)
        cls.prices = validation.candidates()

    def test_original_packets_and_two_distinct_acquisitions_each(self):
        self.assertEqual(peer.model.fingerprint(self.data),
                         "6f50f173990f7930aa6a5c50ebf6bbe6cde620d985f5e82a704541f5b2312f34")
        ref = self.data["reference"]
        for key, count in (("boot", 3), ("vm", 3), ("worker", 6), ("server", 1), ("runtime", 1)):
            self.assertEqual(len({r[key] for pair in ref["hosts"].values() for r in pair}), count)
        for name, (size, *_) in peer.PACKETS.items():
            a, b = ref["hosts"][name]
            for k in ("vm", "boot", "worker", "journal"):
                self.assertNotEqual(a[k], b[k])
            rows = [r for r in ref["rows"] if r["panel"] == name]
            self.assertEqual(len(rows), size)
            for row in rows:
                for field in ("gce_samples_ns", "peer_samples_ns"):
                    self.assertEqual(len(row[field]), 7)
                    self.assertTrue(all(type(n) is int and n > 0 for n in row[field]))

    def test_different_inputs_and_builds_but_known_families(self):
        self.assertEqual(len({r["binary_sha256"] for r in self.rows}), 8)
        for field in ("case", "input_sha256", "request_sha256"):
            self.assertEqual(len({r[field] for r in self.rows}), 78)
        training = peer.model.training()[1]
        aliases = {"dijkstra": "dijkstra_heap", "sort_bs": "sort-bs", "bfs_grid": "grid"}
        # These names are only used to check overlap, never for pricing.
        for r in self.rows:
            if r["panel"] == peer.SENSITIVITY:
                self.assertIn(r["problem"], {"grid", "coins"})
                self.assertIn(r["source_sha256"], {t["source_sha256"] for t in training
                                                   if t["problem"] == r["problem"]})
            else:
                self.assertEqual(r["panel"], peer.MATRIX)
                extension = "rs" if r["language"] == "RUST2024" else "cpp"
                path = peer.model.HERE.parents[1] / "tests" / "contest" / r["problem"] / ("sol." + extension)
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), r["source_sha256"])
                known = aliases.get(r["problem"], r["problem"])
                self.assertTrue(any(t["problem"] == known and t["language"] != r["language"] for t in training))

    def test_price_ignores_identifiers_and_both_cpu_sources(self):
        fields = (*peer.model.native.BASE, "activity", "locality", *peer.model.native.REP_FIELDS)
        observations = [dict({k: r[k] for k in fields},
                             arm="v15", cpu_ns=1, wall_ns=2) for r in self.rows]
        self.assertEqual(validation.times(self.rows, self.prices), validation.times(observations, self.prices))

    def test_reject_reordered_missing_or_changed_evidence(self):
        for change in ("client", "clock", "order", "samples", "missing", "binary"):
            data = copy.deepcopy(self.data)
            measured = data["measurements"]
            if change == "client":
                data["engine"]["client"] = "0" * 64
            elif change == "clock":
                data["clock"] = False
            elif change == "order":
                measured.reverse()
            elif change == "samples":
                data["reference"]["rows"][-1]["peer_samples_ns"][0] += 1
            elif change == "missing":
                measured.pop()
            else:
                measured[0]["binary_sha256"] = measured[1]["input_sha256"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                peer.validate(data)

    def test_same_prediction_uses_both_worker_and_standalone_references(self):
        direct = revision.read(peer.STANDALONE)
        _, _, worker, *_ = revision.validate(revision.read())
        result = peer.compare_boundaries(worker, direct, self.prices["ordinary"])
        self.assertEqual(result["standalone"]["within_30pct"], 14)
        self.assertEqual(result["worker"]["within_30pct"], 20)
        self.assertEqual(result["worker_slower"], 21)
        self.assertEqual(result["median_worker_delta_ns"], 2_051_000)
        self.assertEqual(result["different_whole_ms_decision"], 14)
        self.assertCountEqual(result["changed_30pct"], [f"v12/rep_{op}/{n}"
                              for op in ("copy", "fill") for n in (1, 2, 4)])
        a = next(r for r in worker if r["panel"] == "v12")
        a["expected_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "registrations"):
            peer.compare_boundaries(worker, direct, self.prices["ordinary"])
        direct[0]["gce_samples_ns"].pop()
        with self.assertRaisesRegex(ValueError, "wait4"):
            peer.compare_boundaries(worker, direct, self.prices["ordinary"])

    def test_separate_host_errors_and_joint_deadlines(self):
        scores = peer.score(self.data, self.prices)
        self.assertEqual(set(scores[peer.REPEAT]), {"first_vs_second"})
        for name, n in ((peer.REPEAT, 80), (peer.SENSITIVITY, 48), (peer.MATRIX, 30)):
            self.assertEqual(scores[name]["first_vs_second"]["within_30pct"], n)
        for name, first, second, both, baseline, n, low, high in (
                (peer.SENSITIVITY, 40, 39, 39, 22, 45, 13, 24),
                (peer.MATRIX, 29, 29, 29, 17, 25, 3, 0)):
            group = scores[name]
            self.assertEqual(group["work"]["both_within_30pct"], baseline)
            estimate = group["ordinary"]
            self.assertEqual(estimate["first"]["within_30pct"], first)
            self.assertEqual(estimate["second"]["within_30pct"], second)
            self.assertEqual(estimate["both_within_30pct"], both)
            self.assertEqual(estimate["synthetic_10pct"], dict(stable_inputs=n, false_pass=low,
                                                               false_timeout=high, both_correct=n - low - high))
