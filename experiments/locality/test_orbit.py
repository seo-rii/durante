"""Independent checks for the all-starts study."""
from collections import Counter
from copy import deepcopy
from itertools import groupby
from unittest import TestCase

import numpy as np

from . import benchmark, orbit, revision
from collect import Invalid


class Orbits(TestCase):
    def test_queries_from_successors(self):
        plan = orbit.STUDY.plan()
        self.assertEqual(len({b["binary"] for b in plan["builds"].values()}), 6)
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 60)
        self.assertEqual((plan["seed"], plan["queries"]), (orbit.SEED, orbit.QUERIES))
        queries = np.arange(orbit.QUERIES, dtype=np.uint64)
        rings = {}
        for label, sample in plan["samples"].items():
            size, length, layout = label.split("/")
            n, k = int(size), int(length)
            data, answer = orbit.generate(n, k, layout)
            self.assertEqual(len(data), sample["size"])
            self.assertEqual(benchmark.sha(data), sample["stdin"])
            self.assertEqual(benchmark.sha(answer), sample["stdout"])
            a = np.frombuffer(data, dtype="<u4")
            self.assertEqual(list(a[:3]), [n, k, orbit.QUERIES // n])
            edges = a[3:]
            self.assertTrue(np.array_equal(np.sort(edges), np.arange(n)))
            # Follow one vertex for n steps, checking that it never
            # returns sooner. Together with bijectivity this proves
            # that the graph consists of just one cycle.
            if (n, layout) not in rings:
                here = edges[0]
                for _ in range(n - 1):
                    if not here:
                        self.fail("short cycle")
                    here = edges[here]
                self.assertEqual(here, 0)
                rings[n, layout] = edges
            self.assertTrue(np.array_equal(edges, rings[n, layout]))
            # Directly step from all starts, then weight every query.
            reached = np.arange(n)
            for _ in range(k):
                reached = edges[reached]
            self.assertTrue(np.array_equal(np.sort(reached), np.arange(n)))
            result = np.sum((queries + 1) * (reached[queries % n] + 1), dtype=np.uint64)
            self.assertEqual(answer, f"{result}\n".encode())
        self.assertEqual(len({r.tobytes() for r in rings.values()}), 30)

    def test_schedule(self):
        orders = []
        for cpu in orbit.trial.CPUS:
            schedule = orbit.schedule(cpu)
            self.assertEqual(len(schedule), 5760)
            all_counts = Counter(schedule)
            for name in orbit.labels():
                self.assertEqual(all_counts[name, "native"], 12)
                for arm in orbit.STUDY.clients:
                    self.assertEqual(all_counts[name, arm], 2)
            native, metered = schedule[:4320], schedule[4320:]
            orders.append((native, metered[:720], metered[720:]))
            groups = {}
            for key, group in groupby(native, key=lambda row: row[0].split("/", 1)[1]):
                cells = [name.split("/")[0] for name, _ in group]
                self.assertCountEqual(cells, orbit.BUILDS)
                groups.setdefault(key, []).append(cells)
            self.assertEqual(len(groups), 60)
            for rounds in groups.values():
                for pos in zip(*rounds, strict=True):
                    self.assertEqual(Counter(pos), {k: 2 for k in orbit.BUILDS})
                pairs = Counter((x, y) for row in rounds for x, y in zip(row, row[1:]))
                self.assertEqual(pairs, {(x, y): 2 for x in orbit.BUILDS for y in orbit.BUILDS if x != y})
            first = Counter()
            for (a, arm), (b, peer) in zip(metered[::2], metered[1::2], strict=True):
                self.assertEqual(a, b)
                self.assertNotEqual(arm, peer)
                first[a, arm] += 1
            self.assertEqual(first, {(a, b): 1 for a in orbit.labels() for b in orbit.STUDY.clients})
        for original, reverse in zip(*orders, strict=True):
            self.assertEqual(reverse, original[::-1])

    def test_trial_identity(self):
        study = orbit.STUDY
        runs = revision.read(orbit.ARCHIVE)
        plan = study.plan()
        frozen = orbit.model.read_model()
        for row, change in ((0, {"cpu_ns": 1}), (1, {"case": "x"}), (4320, {"stdout_sha256": "0"*64}),
                            (4321, {"instructions": 1}), (4322, {"uncounted": True})):
            trial = deepcopy(runs[0])
            trial["rows"][row].update(change)
            with self.assertRaises((Invalid, ValueError)):
                study.checked(trial, 0, plan, frozen)
        runs[0]["meta"]["clients"]["plus"] = study.clients["base"]
        with self.assertRaises(Invalid):
            study.checked(runs[0], 0, plan, frozen)

    def test_frozen_result(self):
        result = orbit.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 11520))
        for key, expected in (("base", (24, 38, 104, 139, 109, 51, 0, 115)),
                              ("plus", (33, 2, 77, 139, 128, 52, 29, 95))):
            arm = result["arms"][key]
            groups = (arm["methods"], arm["walk"], arm["lift"], arm["steps"])
            self.assertEqual([q["n"] for q in groups], [180, 150, 150, 180])
            self.assertEqual([q["stable"]["n"] for q in groups], [60, 35, 4, 96])
            for q in (*groups, *arm["by_compiler"].values(), *arm["by_build"].values()):
                for threshold in q["thresholds"].values():
                    self.assertEqual(threshold["slower"] + threshold["closer"] + threshold["unresolved"], q["n"])
            slow = arm["walk"]["thresholds"]["200"]
            self.assertEqual((slow["slower"], slow["closer"]), (32, 115))
            self.assertEqual((arm["absolute"]["within"]["130"], *(q["error"]["within"]["130"] for q in groups),
                              arm["methods"]["stable"]["durante"]["both"],
                              slow["durante"]["detected"], slow["durante"]["closer"]), expected)
