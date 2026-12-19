"""Verify the assembly control's inputs, answers and comparisons without clients."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, unroll
from collect import Invalid


class Unroll(TestCase):
    def test_rings(self):
        plan = unroll.STUDY.plan()
        self.assertEqual((plan["hops"], plan["factors"], plan["seed"]), (12600056, [1, 2, 8, 28], unroll.SEED))
        self.assertEqual(len({b["binary"] for b in plan["builds"].values()}), 4)
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 12)
        for u in plan["factors"]:
            self.assertIn(f"-DUNROLL_COUNT={u}", plan["builds"][f"u{u}"]["command"])
            self.assertEqual(plan["hops"] % u, 0)
        for n in unroll.SIZES:
            traces = {}
            inputs = {}
            for layout in unroll.LAYOUTS:
                text, output = unroll.generate(n, layout)
                row = plan["samples"][f"{n}/{layout}"]
                self.assertEqual((len(text), benchmark.sha(text), benchmark.sha(output)),
                                 (row["size"], row["stdin"], row["stdout"]))
                count, start, hops, *links = np.frombuffer(text, dtype="<u4").tolist()
                self.assertEqual((count, len(links), hops), (n, n, plan["hops"]))
                self.assertLess(start, n)
                self.assertLess(max(links), n)

                # Follow the actual loads for one lap. One visit to every
                # vertex and the return to start account for all full laps.
                trace = np.empty(n, dtype=np.int64)
                vertex = start
                for i in range(n):
                    trace[i] = vertex
                    vertex = links[vertex]
                np.testing.assert_array_equal(np.sort(trace), np.arange(n))
                self.assertEqual(vertex, start)
                self.assertNotEqual(hops % n, 0)
                self.assertEqual(output, f"{trace[hops % n]}\n".encode())
                traces[layout] = trace
                inputs[layout] = text

            np.testing.assert_array_equal(traces["linear"], np.arange(n))
            self.assertFalse(np.array_equal(traces["random"], traces["linear"]))
            self.assertEqual(inputs["near-first"][8:], inputs["far-first"][8:])
            np.testing.assert_array_equal(traces["far-first"], np.roll(traces["near-first"], -1))
            for phase, layout in enumerate(("near-first", "far-first")):
                trace = traces[layout]
                steps = 4 * np.abs(np.roll(trace, -1) - trace)
                np.testing.assert_array_equal(steps > 64, (np.arange(n) + phase) % 2 == 1)
                self.assertTrue(np.all(steps[phase::2] == 4))

    def test_invalid_samples(self):
        for n, layout in ((0, "linear"), (65536, "missing")):
            with self.assertRaises(Invalid):
                unroll.generate(n, layout)

    def test_comparisons(self):
        labels = set(unroll.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, u = a.split("/")
                y, m, v = b.split("/")
                self.assertEqual(n, m)
                if choices:
                    self.assertEqual(x, "u1")
                    self.assertNotEqual(y, x)
                    self.assertEqual(u, v)
                else:
                    self.assertEqual(x, y)
                    self.assertIn((u, v), [("linear", "random"), ("near-first", "far-first")])
            return set(rows)

        with patch.object(unroll.trial, "contrasts", collect):
            result = unroll.comparisons(None)
        self.assertEqual(len(result["methods"]), 36)
        self.assertEqual(result["methods"], result["ordinary"] | result["alternating"])
        for name, by, count in (("methods", "by_unroll", 12), ("layouts", "by_build", 3), ("phases", "by_phase", 3)):
            groups = list(result[by].values())
            self.assertTrue(all(len(g) == count for g in groups))
            self.assertEqual(result[name], set.union(*groups))
            self.assertEqual(len(result[name]), count * len(groups))

    def test_frozen_result(self):
        result = unroll.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 1152))
        for key, expected in (("base", (25, 9, 5, 6, 19, 5, 6, 3, 0)),
                              ("plus", (42, 28, 8, 12, 30, 8, 12, 12, 4))):
            arm = result["arms"][key]
            methods, layouts, phases = arm["methods"], arm["layouts"], arm["phases"]
            self.assertEqual([g["stable"]["n"] for g in (methods, layouts, phases)], [0, 8, 0])
            self.assertEqual((arm["absolute"]["within"]["130"],
                              *(q["error"]["within"]["130"] for q in (methods, layouts, phases)),
                              methods["thresholds"]["200"]["durante"]["closer"],
                              layouts["thresholds"]["200"]["durante"]["detected"],
                              *(arm["by_unroll"][k]["error"]["within"]["130"] for k in unroll.BUILDS[1:])),
                             expected)
            fractions = [r["first"]["far"] / r["first"]["serial"]
                         for name, pair in arm["timings"].items() if name.endswith("-first") for r in pair]
            self.assertEqual(len(fractions), 48)
            if key == "base":
                self.assertEqual((min(fractions), max(fractions)), (0, 1))
            else:
                self.assertTrue(all(0.47 < f < 0.53 for f in fractions))
