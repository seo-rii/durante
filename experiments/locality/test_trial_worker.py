"""Compare equal clocks and disallow substituting partial votes for finished programs."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import trial_worker as trial
from collect import Invalid


class NativeWorker(TestCase):
    def test_timeout_at_any_position_disqualifies_an_input_on_both_cores(self):
        specs = [dict(problem="p", label=key) for key in ("x", "y")]
        def record(i, ns):
            return dict(index=i, limit_ms=256, receipt=dict(result=dict(
                cpu_time_ns=ns, status=trial.limits.votes.AC if ns <= 256_000_000 else trial.limits.votes.TLE)))

        votes = [record(i, ns) for i in (0, 1) for ns in (13, 17, 256_000_000)]
        raw = [dict(rows=[dict(trials=deepcopy(votes))]) for _ in trial.CPUS]
        with patch.object(trial.limits, "vote_cells"):
            self.assertEqual(len(trial.completed(raw, specs, 256)), 2)
            raw[1]["rows"][0]["trials"][3] = record(1, 256_000_001)
            self.assertEqual(trial.completed(raw, specs, 256), {("p", "x"): [[13, 17, 256_000_000]] * 2})
            with self.assertRaises(Invalid):
                trial.completed(raw, specs, 256.0)
            raw[0]["rows"][0]["trials"][0]["receipt"]["result"]["cpu_time_ns"] = 0
            with self.assertRaises(Invalid):
                trial.completed(raw, specs, 256)

    def test_extended_worker_limit_is_separate(self):
        specs = [dict(problem="p", label="x")]
        trials = [dict(index=0, limit_ms=2048,
                       receipt=dict(result=dict(cpu_time_ns=ns, status=trial.limits.votes.AC)))
                  for ns in (300_000_000, 350_000_000, 2_048_000_000)]
        raw = [dict(rows=[dict(trials=deepcopy(trials))]) for _ in trial.CPUS]
        with patch.object(trial.limits, "vote_cells"):
            with self.assertRaises(Invalid):
                trial.completed(raw, specs, 2048)
            long_grid = trial.limits.worker.SUSTAINED_LIMITS
            with self.assertRaises(Invalid):
                trial.completed(raw, specs, 2, deadlines=long_grid)
            self.assertEqual(trial.completed(raw, specs, 2048, deadlines=long_grid),
                             {("p", "x"): [[300_000_000, 350_000_000, 2_048_000_000]] * 2})

    def test_later_medians_win_neither_a_vote_nor_a_rerun(self):
        def pair(worker, a, b, first, second):
            return [dict(cpu=cpu, worker=worker, target_x2=a+b, timer=first, base=second, plus=first)
                    for cpu in trial.CPUS]

        left = pair(1000, 8, 12, 10, 1000)
        right = pair(1, 17, 23, 20, 1)
        result = trial.comparisons([(left, right)])
        self.assertEqual(result["agreed_125"]["n"], 1)
        self.assertEqual({k: result["agreed_125"][k]["both"] for k in trial.READINGS},
                         dict(worker=0, base=0, timer=1, plus=1))
        self.assertEqual(result["slowdowns"]["200"]["plus"]["detected"], 1)
        right[-1]["cpu"] = 0
        with self.assertRaises(Invalid):
            trial.comparisons([(left, right)])

    def test_worker_cases_at_max_limit(self):
        result = trial.score()
        self.assertEqual((result["authority"], result["inputs"], result["excluded"], result["limit_ms"]),
                         ("diagnostic_only", 248, [], 256))
        a = result["aggregate"]
        self.assertEqual([a["absolute"][key]["within"]["130"] for key in trial.READINGS],
                         [197, 112, 125, 125])
        self.assertEqual([a[k]["n"] for k in ("methods", "changes", "builds")], [124, 388, 124])
        for axis, count, worker, timer, plus in (("methods", 50, 47, 49, 50),
                                                  ("changes", 236, 230, 230, 233),
                                                  ("builds", 13, 10, 13, 11)):
            group = a[axis]["agreed_125"]
            self.assertEqual(group["n"], count)
            self.assertEqual([group[k]["both"] for k in ("worker", "timer", "plus")], [worker, timer, plus])

    def test_all_holdout_cases_completed(self):
        result = trial.score(trial.limits.HOLDOUT)
        self.assertEqual((result["inputs"], result["excluded"], result["limit_ms"]), (240, [], 256))
        self.assertEqual(result["by_problem"].keys(), trial.limits.HOLDOUT.studies.keys())
        a = result["aggregate"]
        self.assertEqual([a["absolute"][k]["within"]["130"] for k in trial.READINGS], [224, 72, 27, 28])
        for axis, n, ratios, count, timer, base in (
            ("methods", 120, [104, 91, 89, 88], 49, 49, 49),
            ("changes", 364, [304, 256, 325, 322], 147, 143, 146),
            ("builds", 120, [102, 98, 90, 91], 68, 68, 68),
        ):
            self.assertEqual(a[axis]["n"], n)
            self.assertEqual([a[axis][k]["worse_of_two"]["within"]["130"] for k in trial.READINGS], ratios)
            group = a[axis]["agreed_125"]
            self.assertEqual(group["n"], count)
            self.assertEqual([group[k]["both"] for k in trial.READINGS], [count, timer, base, count])

    def test_independent_problems_at_the_highest_limit(self):
        for batch, limit, hits, ratios, clear in (
                (trial.limits.SEQUENCES, 256, (90, 22, 27, 28), (44, 46, 30, 31), 10),
                (trial.limits.SUSTAINED, 2048, (34, 28, 3, 3), (17, 15, 12, 12), 15),
                (trial.limits.COMPLEXITY, 2048, (24, 13, 1, 4), (12, 6, 7, 4), 12),
                (trial.limits.THRESHOLDS, 2048, (35, 17, 15, 19), (17, 9, 13, 9), 16),
                (trial.limits.AFFINE, 2048, (12, 7, 12, 12), (6, 6, 6, 6), 6),
                (trial.limits.ACCESS, 256, (54, 23, 27, 27), (26, 11, 18, 18), 19),
                (trial.limits.TRANSFERS, 256, (45, 8, 5, 11), (19, 11, 8, 13), 13),
                (trial.limits.ARRAYS, 256, (36, 8, 5, 6), (18, 15, 13, 14), 9),
                (trial.limits.RECORDS, 2048, (22, 16, 4, 4), (9, 7, 7, 1), 7),
                (trial.limits.ROUTES, 2048, (39, 17, 16, 18), (17, 11, 6, 5), 19),
                (trial.limits.QUERIES, 2048, (45, 16, 20, 22), (19, 17, 8, 5), 17),
                (trial.limits.LINEAGE, 2048, (21, 10, 2, 3), (7, 6, 7, 7), 6),
                (trial.limits.STRINGS, 2048, (41, 18, 15, 16), (14, 15, 9, 9), 18),
                (trial.limits.SEARCHES, 2048, (42, 16, 2, 2), (19, 19, 18, 18), 12),
                (trial.limits.WORKLOADS, 2048, (32, 17, 6, 6), (16, 15, 12, 13), 15),
                (trial.limits.SCANS, 2048, (39, 22, 16, 18), (19, 18, 6, 4), 21),
                (trial.limits.STRUCTURES, 2048, (36, 25, 5, 5), (20, 19, 6, 6), 2),
                (trial.limits.GRIDS, 2048, (28, 6, 2, 2), (9, 13, 13, 13), 12),
                (trial.limits.CHALLENGES, 2048, (85, 12, 15, 14), (31, 33, 30, 31), 23),
                (trial.limits.ARRANGEMENTS, 2048, (35, 7, 9, 9), (16, 16, 16, 16), 12),
                (trial.limits.DENSITY, 256, (48, 22, 4, 4), (24, 9, 12, 11), 19)):
            result = trial.score(batch)
            self.assertEqual((result["limit_ms"], result["excluded"]), (limit, []))
            self.assertEqual(result["inputs"], len(result["readings"]))
            a = result["aggregate"]
            self.assertEqual(tuple(a["absolute"][k]["within"]["130"] for k in trial.READINGS), hits)
            m = a["methods"]
            self.assertEqual(tuple(m[k]["worse_of_two"]["within"]["130"] for k in trial.READINGS), ratios)
            self.assertEqual(m["agreed_125"]["n"], clear)
            ordered = (13 if batch is trial.limits.ROUTES else 9 if batch is trial.limits.TRANSFERS else
                       16 if batch is trial.limits.ACCESS else 17 if batch is trial.limits.SCANS else
                       0 if batch is trial.limits.STRUCTURES else 20 if batch is trial.limits.CHALLENGES else
                       16 if batch is trial.limits.DENSITY else clear)
            self.assertEqual(m["agreed_125"]["plus"]["both"], ordered)

    def test_all_extension_cases_completed(self):
        result = trial.score(trial.limits.EXTENSION)
        self.assertEqual((result["inputs"], result["excluded"], result["limit_ms"]), (144, [], 256))
        self.assertEqual(result["by_problem"].keys(), {"echo", "bundles", "closure"})
        a = result["aggregate"]
        self.assertEqual([a["absolute"][key]["within"]["130"] for key in trial.READINGS],
                         [127, 36, 62, 62])
        for axis, n, count, worker, timer, plus in (("methods", 72, 54, 54, 54, 54),
                                                  ("changes", 228, 130, 130, 129, 129),
                                                  ("builds", 72, 48, 48, 48, 36)):
            self.assertEqual(a[axis]["n"], n)
            group = a[axis]["agreed_125"]
            self.assertEqual(group["n"], count)
            self.assertEqual([group[k]["both"] for k in ("worker", "timer", "plus")], [worker, timer, plus])
