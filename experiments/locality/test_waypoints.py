"""Validate both route solvers and the cost oracle on explicit road maps."""
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import waypoints as study
from collect import Invalid


ANSWERS = {
    (8192, "local"): (5345966615290, 512),
    (8192, "wide"): (8812535395578, 8123),
    (65536, "local"): (765587206067337, 512),
    (65536, "wide"): (562605654649993, 64934),
    (1048576, "local"): (35127020021437753, 512),
    (1048576, "wide"): (34352031152348985, 657494),
}
INVALID = (
    (0, 4, 0, 1, "L"), (1048580, 4, 0, 1, "L"), (8, 0, 0, 1, "R"), (8, 2, 0, 1, "R"),
    (8, 16, 0, 1, "R"), (12, 6, 0, 1, "R"), (9, 8, 0, 1, "R"), (8, 4, 8, 1, "R"),
    (8, 4, -1, 1, "R"), (8, 4, 0, -1, "L"), (8, 4, 0, 1048577, "L"), (8, 4, 0, 2, ""),
    (8, 4, 0, 2, "Lr"), (8, 4, 0, 2, "LRX"), (8, 4, 0, 2, "L" * 65),
)


def small_inputs():
    yield from ((4, 4, 3, 0, "L"), (12, 4, 8, 257, "R"), (16, 16, 0, 65, "LR" * 32))
    random = Random(0x731CE)
    for _ in range(20):
        width = 2 ** random.randrange(2, 8)
        n = width * random.randrange(1, 7)
        itinerary = "".join(random.choices("LR", k=random.randrange(1, 30)))
        yield n, width, random.randrange(n), random.randrange(1, 200), itinerary


def explicit(n, width, start, hops, itinerary):
    roads = []
    for u in range(n):
        base = (u // width) * width
        left = base + (109 * u + 1) % width
        right = base + (221 * u + 7) % width
        roads.append({"L": (left, 1 + (17 * u + 31 * left + 41) % 65521),
                      "R": (right, 1 + (17 * u + 31 * right + 97) % 65521)})
    paid, current, visited = 0, start, set()
    for i in range(hops):
        visited.add(current)
        current, cost = roads[current][itinerary[i % len(itinerary)]]
        paid += cost
    return paid * n + current, len(visited)


def encode(args):
    return ("%d %d %d %d %s\n" % args).encode()


class Waypoints(TestCase):
    def test_rolling_route_matches_explicit_maps(self):
        for args in small_inputs():
            self.assertEqual(study.route(*args), explicit(*args), args)

    def test_bounds_and_syntax(self):
        for args in (*INVALID, (8.0, 4, 0, 1, "L"), (8, 4, True, 1, "R"), (8, 4, 0, 1, b"R")):
            with self.assertRaises(Invalid):
                study.route(*args)
        for args in ((8192.0, "wide"), (8192, "other"), (65537, "local")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_registered_outputs_and_distinct_departures(self):
        self.assertCountEqual(study.SAMPLES, ANSWERS)
        self.assertCountEqual(study.labels(), [f"{c}/{n}/{o}" for c in ("gcc", "rust") for n, o in ANSWERS])
        self.assertLess(1048576 * 65521 * 1048576 + 1048575, 2**64)
        for (n, order), expected in ANSWERS.items():
            width = 512 if order == "local" else n
            hops = {8192: 32768, 65536: 262144, 1048576: 1000000}[n]
            args = (n, width, n // 3, hops, "LRRLLRLRRRLLRRL")
            self.assertEqual(study.route(*args), expected)
            self.assertEqual(study.generate(n, order), (encode(args), f"{expected[0]}\n".encode()))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_native_programs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = study.prepare(root)
            self.assertEqual(study.trial.model.fingerprint(plan), study.REGISTRATION)
            self.assertEqual(set(cases), set(study.labels()))
            self.assertEqual(len({c.stdin for c in cases.values()}), 6)
            self.assertEqual(len({c.stdout_sha256 for c in cases.values()}), 6)
            good = [study.generate(*sample) for sample in study.SAMPLES]
            good.extend((encode(args), f"{explicit(*args)[0]}\n".encode()) for args in small_inputs())
            bad = [encode(args) for args in INVALID]
            bad.extend((b"", b"8 4 1 2 R extra", b"8 +4 1 2 L", b"8 4 1 2R", b"4294967304 4 1 2 L"))
            for build in study.BUILDS:
                for raw, expected in good:
                    run = subprocess.run([root / build], input=raw, capture_output=True, check=True, timeout=20)
                    self.assertEqual((run.stdout, run.stderr), (expected, b""), (build, raw))
                for raw in bad:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=20)
                    self.assertGreater(run.returncode, 0, (build, raw))
                    self.assertEqual(run.stdout, b"")
