"""Verify segment handoffs and answers without the clients or guest binaries."""
from itertools import product
from unittest import TestCase

import numpy as np

from . import benchmark, relay
from collect import Invalid


class Relay(TestCase):
    def test_sequences_and_answers(self):
        plan = relay.STUDY.plan()
        self.assertEqual(len({b["binary"] for b in plan["builds"].values()}), 4)
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 24)
        self.assertEqual((plan["hops"], plan["seed"]), (7077888, relay.SEED))
        for n, layout in product(relay.SIZES, relay.LAYOUTS):
            order = None
            for k in relay.STEPS:
                row = plan["samples"][f"{n}/{k}/{layout}"]
                text, answer = relay.generate(n, k, layout)
                self.assertEqual((len(text), benchmark.sha(text), benchmark.sha(answer)),
                                 (row["size"], row["stdin"], row["stdout"]))
                data = np.frombuffer(text, dtype="<u4")
                rounds = relay.HOPS // n
                self.assertEqual(list(data[:3]), [n, k, rounds])
                links, starts = data[3:3+n], data[3+n:]
                self.assertEqual(len(starts) * k * rounds, relay.HOPS)

                # Reconstruct every address read in one lap from the
                # materialized starts. Each endpoint must hand off to the
                # very next segment, including the wrap into another lap.
                trace = np.empty((len(starts), k), dtype=np.uint32)
                vertices = starts
                for j in range(k):
                    trace[:, j] = vertices
                    vertices = links[vertices]
                np.testing.assert_array_equal(vertices, np.roll(starts, -1))
                if order is None:
                    order = trace.ravel()
                    np.testing.assert_array_equal(np.sort(order), np.arange(n))
                    self.assertEqual(np.array_equal(order, np.arange(n)), layout == "linear")
                else:
                    np.testing.assert_array_equal(trace.ravel(), order)
                # Expand every query rather than reducing the sum by lap.
                weights = np.arange(1, relay.HOPS // k + 1, dtype=np.uint64).reshape(rounds, -1)
                total = np.sum(weights * (starts + 1) * (vertices + 1), dtype=np.uint64)
                self.assertEqual(answer, f"{total}\n".encode())

    def test_invalid_samples(self):
        for bad in ((0, 4, "random"), (4608, 0, "linear"), (4608, 144, "missing"), (589824, 5, "linear")):
            with self.assertRaises(Invalid):
                relay.generate(*bad)

    def test_frozen_result(self):
        result = relay.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2304))
        for key, expected in (("base", (44, 8, 24, 35, 4, 0, 31, 12, 6)),
                              ("plus", (69, 27, 37, 41, 29, 8, 31, 23, 39))):
            arm = result["arms"][key]
            groups = (arm["methods"], arm["layouts"], arm["steps"])
            self.assertEqual([q["n"] for q in groups], [48, 48, 72])
            self.assertEqual([q["stable"]["n"] for q in groups], [32, 29, 3])
            for splits in (arm["by_length"], arm["by_compiler"]):
                self.assertEqual(sum(x["n"] for x in splits.values()), 48)
                self.assertEqual(sum(x["stable"]["durante"]["both"] for x in splits.values()), expected[4])
            slow = arm["methods"]["thresholds"]["200"]
            self.assertEqual((slow["slower"], slow["closer"], slow["unresolved"]), (15, 31, 2))
            first = arm["methods"]["first"]["agreed"]
            self.assertEqual((first["n"], first["cpu"]["both"]), (48, 48))
            self.assertEqual((arm["absolute"]["within"]["130"], *(q["error"]["within"]["130"] for q in groups),
                              arm["methods"]["stable"]["durante"]["both"],
                              slow["durante"]["detected"], slow["durante"]["closer"],
                              arm["layouts"]["thresholds"]["200"]["durante"]["detected"],
                              first["durante"]["both"]), expected)
