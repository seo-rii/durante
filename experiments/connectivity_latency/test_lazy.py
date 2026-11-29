import random
import subprocess
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().with_name("lazy_snapshot.cpp")


def answers(vertices, events):
    """Rebuild an independent union-find from the active edges for each query."""
    active = set()
    output = []
    for kind, u, v in events:
        edge = tuple(sorted((u, v)))
        if kind == "+":
            active.add(edge)
        elif kind == "-":
            active.remove(edge)
        else:
            parent = list(range(vertices))

            def root(vertex):
                while vertex != parent[vertex]:
                    parent[vertex] = parent[parent[vertex]]
                    vertex = parent[vertex]
                return vertex

            for a, b in active:
                parent[root(a)] = root(b)
            output.append("YES" if root(u) == root(v) else "NO")
    return "".join(value + "\n" for value in output)


class LazySnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.binary = Path(directory.name) / "lazy_snapshot"
        subprocess.run(["g++", "-std=c++20", "-O2", SOURCE, "-o", cls.binary], check=True)

    def check(self, vertices, events):
        data = f"{vertices} {len(events)}\n" + "".join(
            f"{kind} {u + 1} {v + 1}\n" for kind, u, v in events
        )
        actual = subprocess.run([self.binary], input=data, text=True, capture_output=True, check=True)
        self.assertEqual(actual.stdout, answers(vertices, events))

    def test_splits_reinsertions_and_successive_queries(self):
        events = [
            ("?", 1, 0), ("?", 0, 0), ("+", 0, 0), ("+", 0, 1), ("+", 1, 2),
            ("+", 2, 0), ("?", 0, 2), ("?", 2, 3), ("-", 1, 0), ("?", 0, 1),
            ("-", 0, 2), ("?", 1, 0), ("?", 2, 1), ("+", 1, 0), ("?", 0, 2),
            ("-", 0, 0), ("-", 2, 1), ("-", 0, 1), ("?", 1, 0), ("?", 2, 2),
            ("+", 3, 3), ("-", 3, 3),
        ]
        self.check(4, events)
        self.check(1, [])

    def test_random_update_and_query_batches(self):
        rng = random.Random(4250931)
        for vertices in (1, 2, 9, 23):
            active = set()
            events = []
            for _ in range(35):
                for _ in range(rng.randrange(9)):
                    u, v = rng.randrange(vertices), rng.randrange(vertices)
                    edge = tuple(sorted((u, v)))
                    if edge in active:
                        active.remove(edge)
                        events.append(("-", u, v))
                    else:
                        active.add(edge)
                        events.append(("+", u, v))
                for _ in range(rng.randrange(12)):
                    events.append(("?", rng.randrange(vertices), rng.randrange(vertices)))
            with self.subTest(vertices=vertices):
                self.check(vertices, events)


if __name__ == "__main__":
    unittest.main()
