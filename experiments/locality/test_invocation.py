"""Check matched short and long executions without asserting a speed threshold."""
from collections import Counter
from statistics import median
import unittest

from experiments.locality import invocation as study


class Invocation(unittest.TestCase):
    def test_archive_and_balanced_orders(self):
        data = study.revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data), "5cb11d9de013a73f78b4bcb4fb3abe6a504b3611b9d8166a77753ea18bb8c901")
        result = study.score(data)
        self.assertEqual((result["launches"], result["repetitions"], len(result["cases"])), (960, 24, 10))
        runs = data["runs"]
        positions = Counter((r["case"], r["arm"], i % 4) for i, r in enumerate(runs))
        self.assertEqual(len(positions), 160)
        self.assertEqual(set(positions.values()), {6})
        for name, measurements in result["cases"].items():
            task, size, language = name.split("-")
            for arm in study.ARMS:
                def measured(n):
                    return median(r["cpu_ns"] for r in runs if r["case"] == f"{task}-{n}-{language}"
                                  and r["arm"] == arm)
                self.assertEqual(measurements["cpu_ms"][arm], measured(size) / 1e6)
                self.assertEqual(measurements["increase_ms"][arm], (measured(size) - measured(1)) / 1e6)

    def test_different_build_order_clock_or_counters(self):
        for reason in ("build", "reorder", "clock", "short", "engine", "cost", "changed"):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                data = study.revision.read(study.ARCHIVE)
                rows = data["runs"]
                if reason == "build":
                    data["contract"]["solvers"]["CPP20"] = "0" * 64
                elif reason == "clock":
                    data["contract"]["clock"] = 0
                elif reason == "reorder":
                    rows[0], rows[1] = rows[1], rows[0]
                elif reason == "short":
                    rows.pop()
                elif reason == "engine":
                    rows[1]["instructions"] = 1
                elif reason == "cost":
                    rows[0]["cpu_ns"] = True
                elif reason == "changed":
                    rows[2]["instructions"] += 1
                study.score(data)
