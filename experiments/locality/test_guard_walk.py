"""Check the independent ring experiment without launching a native program."""
from collections import Counter
from copy import deepcopy
import struct
from unittest import TestCase

import numpy as np

from . import benchmark, guard_walk as study, revision
from collect import Invalid


class GuardWalk(TestCase):
    def test_full_answers_by_binary_lifting(self):
        plan = study.ORIGINAL.plan()
        self.assertEqual(len({b["binary"] for b in plan["builds"].values()}), 5)
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 16)
        for name, sample in plan["samples"].items():
            length, layout = name.split("/")
            text, answer = study.generate(int(length), layout)
            self.assertEqual(len(text), sample["size"])
            self.assertEqual(benchmark.sha(text), sample["stdin"])
            self.assertEqual(benchmark.sha(answer), sample["stdout"])
            n, q, steps = struct.unpack_from("<III", text)
            self.assertEqual((n, q, steps), (int(length), 65537, 193))
            edges = np.frombuffer(text, dtype="<u4", offset=12)
            self.assertTrue(np.array_equal(np.sort(edges), np.arange(n)))
            vertices = np.arange(q) % n
            while steps:
                if steps & 1:
                    vertices = edges[vertices]
                edges = edges[edges]
                steps >>= 1
            value = 14695981039346656037
            for v in vertices:
                value = ((value ^ int(v)) * 1099511628211) & (2**64 - 1)
            self.assertEqual(answer, f"{value}\n".encode())

    def test_build_positions_neighbors_and_crossovers(self):
        for cpu in study.trial.CPUS:
            schedule = study.schedule(cpu)
            self.assertEqual(len(schedule), 1120)
            all_counts = Counter(schedule)
            for name in study.labels():
                self.assertEqual(all_counts[name, "native"], 10)
                for arm in study.ORIGINAL.clients:
                    self.assertEqual(all_counts[name, arm], 2)
            for spec in study.ORIGINAL.plan()["samples"]:
                builds = [case.split("/")[0] for case, arm in schedule
                          if arm == "native" and case.endswith("/" + spec)]
                order = [builds[i:i+5] for i in range(0, 50, 5)]
                for pos in zip(*order, strict=True):
                    self.assertEqual(Counter(pos), {k: 2 for k in study.BUILDS})
                edges = Counter((a, b) for group in order for a, b in zip(group, group[1:]))
                self.assertEqual(edges, {(a, b): 2 for a in study.BUILDS for b in study.BUILDS if a != b})
            pairs = schedule[800:]
            first = []
            for (a, arm), (b, peer) in zip(pairs[::2], pairs[1::2], strict=True):
                self.assertEqual(a, b)
                self.assertNotEqual(arm, peer)
                first.append((a, arm))
            self.assertEqual(Counter(first), {(name, arm): 1 for arm in study.ORIGINAL.clients for name in study.labels()})

    def test_reject_wrong_arm_output_and_reference(self):
        runs = revision.read(study.ARCHIVE)
        plan, model = study.ORIGINAL.plan(), study.model.read_model()
        for row, changes in ((0, {"arm": "plus"}), (1, {"stdout_sha256": "0"*64}),
                             (100, {"clock": True}), (799, {"cpu_ns": 0}), (800, {"case": "another"}),
                             (801, {"clock": True})):
            trial = deepcopy(runs[0])
            trial["rows"][row].update(changes)
            with self.assertRaises(Invalid):
                study.ORIGINAL.checked(trial, 0, plan, model)
        with self.assertRaises(Invalid):
            study.ORIGINAL.checked(runs[0], 2, plan, model)
        with self.assertRaises(ValueError):
            study.ORIGINAL.score(runs[:-1])
        runs[1]["meta"]["machine"] = "different"
        with self.assertRaises(Invalid):
            study.ORIGINAL.score(runs)

    def test_pinned_scores(self):
        result = study.ORIGINAL.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2240))
        for arm in result["arms"].values():
            self.assertEqual(arm["absolute"]["n"], 80)
            self.assertEqual(arm["repeat"]["n"], 160)
            self.assertEqual(arm["layouts"]["n"], 60)
            self.assertEqual(arm["checked_vs_unchecked"]["n"], 32)
            self.assertEqual(arm["absolute"]["within"]["130"], 21)
            self.assertEqual(arm["layouts"]["error"]["within"]["130"], 31)
            self.assertEqual(arm["checked_vs_unchecked"]["error"]["within"]["130"], 1)
            self.assertEqual(arm["layouts"]["stable"]["durante"]["both"], 24)
            for threshold, slower in (("200", 22), ("400", 5)):
                stats = arm["layouts"]["thresholds"][threshold]
                self.assertEqual((stats["slower"], stats["durante"]["detected"]), (slower, 0))
            self.assertFalse(any(t["first"]["serial"] for pair in arm["timings"].values() for t in pair))
            for group in (arm["layouts"], arm["checked_vs_unchecked"], *arm["by_build"].values()):
                for threshold in group["thresholds"].values():
                    self.assertEqual(threshold["slower"] + threshold["closer"] + threshold["unresolved"],
                                     group["n"])

    def test_expanded_comparison(self):
        result = study.EXPANDED.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2240))
        for key, expected in (("base", (21, 31, 1, 24, 0, 34, 0)), ("plus", (68, 44, 26, 29, 21, 30, 5))):
            arm = result["arms"][key]
            layouts = arm["layouts"]
            slow = layouts["thresholds"]["200"]
            self.assertEqual((slow["slower"], slow["closer"], layouts["stable"]["n"]), (22, 34, 29))
            self.assertEqual((arm["absolute"]["within"]["130"], layouts["error"]["within"]["130"],
                              arm["checked_vs_unchecked"]["error"]["within"]["130"],
                              layouts["stable"]["durante"]["both"], slow["durante"]["detected"],
                              slow["durante"]["closer"], layouts["thresholds"]["400"]["durante"]["detected"]),
                             expected)
        with self.assertRaises(Invalid):
            study.ORIGINAL.score(revision.read(study.EXPANDED.archive))
