"""Independent checks of predecessor answers, query multisets and frozen comparisons."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, lookup
from collect import Invalid


class Lookup(TestCase):
    def test_answers_by_search(self):
        plan = lookup.STUDY.plan()
        self.assertEqual(len({b["binary"] for b in plan["builds"].values()}), 4)
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 30)
        self.assertEqual((plan["queries"], plan["tile"], plan["hot"], plan["seed"]),
                         (196608, 1024, 64, lookup.SEED))
        weights = np.arange(1, lookup.QUERIES + 1, dtype=np.uint64)
        for n in lookup.SIZES:
            by_order = {}
            for layout in lookup.LAYOUTS:
                sample = plan["samples"][f"{n}/{layout}"]
                text, answer = lookup.generate(n, layout)
                self.assertEqual(len(text), sample["size"])
                self.assertEqual(benchmark.sha(text), sample["stdin"])
                self.assertEqual(benchmark.sha(answer), sample["stdout"])
                words = np.frombuffer(text, dtype="<u4")
                self.assertEqual(list(words[:2]), [n, lookup.QUERIES])
                keys, queries = words[2:2+n], words[2+n:]
                self.assertEqual(len(queries), lookup.QUERIES)
                by_order[layout] = queries
                if layout == "sorted":
                    insertion = keys
                    ordered = np.sort(keys)
                    self.assertFalse(np.array_equal(insertion, ordered))
                    self.assertGreater(ordered[0], 0)
                    self.assertTrue(np.all(ordered[:-1] < ordered[1:]))
                else:
                    np.testing.assert_array_equal(keys, insertion)
                ranks = np.searchsorted(ordered, queries, side="right")
                if layout.startswith("hot-"):
                    distinct, counts = np.unique(queries, return_counts=True)
                    self.assertEqual(len(distinct), 64)
                    self.assertEqual(len(np.unique(ranks)), 64)
                    self.assertTrue(np.all(counts == 3072))
                else:
                    self.assertEqual(queries.min(), 0)
                    self.assertEqual(queries.max(), 2**32 - 1)
                    np.testing.assert_array_equal(np.unique(ranks), np.arange(n + 1))
                hits = np.insert(ordered, 0, 0)[ranks]
                self.assertTrue(np.any(hits == queries))
                self.assertTrue(np.any(hits != queries))
                answer_by_search = np.sum(weights * hits, dtype=np.uint64)
                self.assertEqual(answer, f"{answer_by_search}\n".encode())

            full, hot = by_order["sorted"], by_order["hot-sorted"]
            np.testing.assert_array_equal(full, np.sort(by_order["random"]))
            np.testing.assert_array_equal(hot, np.sort(by_order["hot-random"]))
            np.testing.assert_array_equal(full, by_order["reverse"][::-1])
            np.testing.assert_array_equal(full.reshape(-1, 1024),
                                          np.sort(by_order["tile"].reshape(-1, 1024), axis=1))

    def test_invalid_samples(self):
        for n, layout in ((0, "random"), (42, "sorted"), (8192, "none")):
            with self.assertRaises(Invalid):
                lookup.generate(n, layout)

    def test_comparisons(self):
        labels = set(lookup.labels())

        def check(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                build_a, n_a, layout_a = a.split("/")
                build_b, n_b, layout_b = b.split("/")
                self.assertEqual(n_a, n_b)
                if choices:
                    self.assertEqual(layout_a, layout_b)
                    self.assertEqual(build_a.split("-")[0], build_b.split("-")[0])
                    self.assertTrue(build_a.endswith("-tree") and build_b.endswith("-vector"))
                else:
                    self.assertEqual(build_a, build_b)
                    self.assertNotEqual(layout_a, layout_b)
            return set(rows)

        with patch.object(lookup.trial, "contrasts", check):
            groups = lookup.comparisons(None)
        self.assertEqual([len(groups[k]) for k in ("methods", "full", "hot", "reuse", "shuffled")],
                         [60, 60, 20, 40, 20])
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["full"] | groups["hot"])
        self.assertEqual(groups["shuffled"], {(a, b) for a, b in groups["full"] if b.endswith("/random")})

    def test_frozen_result(self):
        result = lookup.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2880))
        for name, ratios, full, shuffled in (("base", 21, 20, 13), ("plus", 22, 19, 11)):
            arm = result["arms"][name]
            groups = [arm[k] for k in ("methods", "full", "hot", "reuse", "shuffled")]
            self.assertEqual(arm["absolute"]["within"]["130"], 48)
            self.assertEqual([g["stable"]["n"] for g in groups], [42, 25, 8, 8, 16])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [42, full, 8, 7, shuffled])
            self.assertEqual([g["error"]["within"]["130"] for g in groups], [ratios, 40, 10, 29, 8])
            slow = arm["shuffled"]["thresholds"]["200"]
            self.assertEqual((slow["slower"], slow["durante"]["detected"]), (6, 0))
            later = arm["methods"]["first"]["agreed"]
            self.assertEqual((later["n"], later["cpu"]["both"], later["durante"]["both"]), (60, 56, 60))
