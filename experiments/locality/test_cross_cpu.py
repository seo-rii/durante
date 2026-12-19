"""Exercise synthetic changes and replay the registered CPU comparison."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from experiments.locality import cross_cpu as study, revision
from experiments.locality.test_working_set import synthetic_run


class CrossCPU(TestCase):
    @classmethod
    def setUpClass(cls):
        hosts = {k: dict(cpu=3 if k == "validation" else 2, model="cpu", kernel="kernel")
                 for k in (*revision.PANELS, "validation")}
        external = revision.independent.load(revision.validation.INPUTS)[1]
        cls.first = dict(meta=revision.contract(), hosts=hosts, chains=dict(rows=[]), dependencies=dict(rows=[]),
                         development=list(map(synthetic_run, study.model.training()[1])),
                         independent=list(map(synthetic_run, external)),
                         contest=list(map(synthetic_run, study.contest.read())))
        cls.panels = study._panels(cls.first)
        other = deepcopy(cls.first)
        for host in other["hosts"].values():
            host["cpu"] += 3
        for k in ("development", "independent", "contest"):
            for r in other[k]:
                r["wall_ns"] += 1
        cls.repeat = study.pack(other)

    def test_registered_cross_cpu_observations(self):
        data = revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data),
                         "10cb6345584a73580a8abd273b2694cc35a07a9bd9611dd33bca806bf5cbd7a1")
        result = study.score(revision.read(), data)
        self.assertEqual(result["cpus"], dict(fresh=[2, 5], refine=[2, 5], validation=[3, 6]))
        self.assertEqual(result["single_thread"]["n"], 329)
        self.assertEqual(result["single_thread"]["raw_changed"], 0)
        self.assertEqual(result["multithread"],
                         dict(n=56, raw_changed=26, instructions_changed=25, priced_work_changed=26,
                              estimate_changed=25, max_ns=981664, max_pct=2.29458))
        limits = result["contest"]["distinct_cpu_limits"]
        self.assertEqual((limits["n"], limits["split"], limits["flips"]), (54, 0, 0))

    def test_registered_labels_and_projection(self):
        rows = self.repeat["observations"]
        self.assertEqual({k: len(v) for k, v in rows.items()},
                         dict(fresh=128, refine=128, independent=105, contest=24))
        labels = Counter(r["problem"] for panel in self.panels.values() for r in panel
                         if r["problem"].startswith(study.THREADS))
        self.assertEqual(labels, {
            "parallel-divisor-interval": 16, "parallel-disk-union": 8,
            "parallel-squarefree": 8, "parallel-word-bigrams": 8,
            "thread-bit-count": 4, "thread-even-powers": 4,
            "thread-coprime-census": 4, "thread-divisors": 4})

    def test_timing_raw_units_rounding_and_verdict_changes(self):
        repeat = deepcopy(self.repeat)
        rows = repeat["observations"]
        for multi, changes in ((False, dict(movs_entries=1)), (True, dict(instructions=1_000_000))):
            i = next(i for i, r in enumerate(self.panels["fresh"])
                     if r["problem"].startswith(study.THREADS) == multi)
            rows["fresh"][i].update(changes)
        rows["contest"][0]["instructions"] = 10_000_000_000  # Cross both limits.
        rows["contest"][1]["instructions"] += 1  # Same rounded estimate.
        repeat["observations_sha256"] = study.model.fingerprint(rows)
        result = study.score(self.first, repeat)
        self.assertEqual(result["cpus"], dict(fresh=[2, 5], refine=[2, 5], validation=[3, 6]))
        counts = ("n", "raw_changed", "priced_work_changed", "estimate_changed")
        for group, expected in (("single_thread", [329, 3, 2, 1]), ("multithread", [56, 1, 1, 1])):
            self.assertEqual([result[group][k] for k in counts], expected)
        self.assertEqual(result["multithread"]["max_pct"], round(100 * 35_470 / 1_195_708, 5))
        self.assertEqual(result["panels"]["independent"]["raw_changed"], 0)
        limits = result["contest"]["distinct_cpu_limits"]
        self.assertEqual((limits["n"], limits["split"], limits["flips"]), (54, 0, 2))

    def test_reject_changed_installation_cpu_and_capture(self):
        for section, key, value in (("meta", "clock", 1), ("meta", "client", "changed"),
                                    ("fresh", "cpu", 2), ("refine", "cpu", True),
                                    ("validation", "kernel", "other"), ("fresh", "model", "other")):
            repeat = deepcopy(self.repeat)
            target = repeat["meta"] if section == "meta" else repeat["hosts"][section]
            target[key] = value
            with self.subTest(section=section, key=key), self.assertRaises(ValueError):
                study._attach(self.first, self.panels, repeat)
        with self.assertRaises(ValueError):
            study._attach(self.first, self.panels, dict(self.repeat, observations_sha256="bad"))

    def test_reject_rehashed_wrong_order_missing_input_reuse_and_invalid_counters(self):
        for modify in (lambda rows: rows["fresh"].reverse(), lambda rows: rows["refine"].pop(),
                       lambda rows: rows["independent"][0].update(input_sha256="changed"),
                       lambda rows: rows.update(contest=self.first["contest"]),
                       lambda rows: rows["contest"][0].update(instructions=True)):
            repeat = deepcopy(self.repeat)
            modify(repeat["observations"])
            repeat["observations_sha256"] = study.model.fingerprint(repeat["observations"])
            with self.subTest(modify=modify), self.assertRaises(ValueError):
                study._attach(self.first, self.panels, repeat)
