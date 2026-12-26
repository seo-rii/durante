"""Check the reverse scan against membership in each explicit request interval."""
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import recentids
from collect import Invalid


N = 2097152
SEED = 0xA34FC7602D8195EB
ORDERS = ("uniform", "local")
INVALID = ((0, "local", 0), (N + 1, "uniform", 1), (1, "other", 1),
           (1, "uniform", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    count = max(1, n // 4)
    ids = [draw(count) for _ in range(n)]
    requests = []
    for i in range(n):
        offset = i - i % 4096 if order == "local" else 0
        stop = min(offset + 4096, n) if order == "local" else n
        requests.append(offset + draw(stop - offset))
    ends = [*range(4096, n, 4096), n]
    queries = [(end, draw(count), draw(end)) for end in ends for _ in range(64)]
    return ids, requests, queries


def explicit(ids, requests, queries):
    history = [ids[key] for key in requests]
    return sum(number for number, (end, target, start) in enumerate(queries, 1)
               if target in history[start:end])


class RecentIds(TestCase):
    def test_all_small_intervals_and_overlapping_queries(self):
        for n in range(1, 4):
            queries = [(end, target, start) for end in range(1, n + 1)
                       for target in range(3) for start in range(end)]
            for ids in product(range(2), repeat=n):
                for requests in product(range(n), repeat=n):
                    self.assertEqual(recentids.weighted_matches(ids, requests, queries),
                                     explicit(ids, requests, queries), (ids, requests))
        # Identity 1 first appears at index 2. Identity 0 persists across the boundary.
        queries = [(2, 1, 0), (2, 0, 1), (3, 1, 2), (3, 0, 1), (3, 0, 2)]
        self.assertEqual(recentids.weighted_matches([0, 0, 1], [1, 0, 2], queries), 2 + 3 + 4)

    def test_draw_order_and_partial_batches(self):
        sizes = (1, 3, 4, 7, 8, 9, 4095, 4096, 4097, 8192, 8195)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            ids, requests, queries = recentids.stream(*args)
            self.assertEqual((list(ids), list(requests), queries), expected, args)
            self.assertEqual(recentids.solve(*args), explicit(*expected), args)
        ids, uniform, queries = recentids.stream(8193, "uniform", SEED)
        other, local, same = recentids.stream(8193, "local", SEED)
        self.assertEqual((ids, queries), (other, same))
        self.assertNotEqual(uniform, local)
        self.assertTrue(all(i // 4096 == key // 4096 for i, key in enumerate(local)))
        self.assertEqual(local[-1], 8192)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "uniform", 0), (1.0, "local", 1), (1, "uniform", False)):
            with self.assertRaises(Invalid):
                recentids.solve(*args)
        for sample in ((16384.0, "uniform"), (4096, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                recentids.generate(*sample)

    def test_balanced_capture_orders(self):
        labels = set(recentids.labels())
        left, right = recentids.schedule(0), recentids.schedule(2)
        self.assertEqual(Counter(left), {(name, arm): count for name in labels
                                        for arm, count in (("native", 8), ("base", 2), ("plus", 2))})
        split = 8 * len(labels)
        mid = split + 2 * len(labels)
        self.assertEqual(right, left[:split][::-1] + left[split:mid][::-1] + left[mid:][::-1])

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(recentids.SAMPLES, samples)
        self.assertEqual(recentids.METHODS, ("direct", "mapped"))
        self.assertEqual(len(set(recentids.labels())), 32)
        plan = recentids.STUDY.plan()
        self.assertEqual((plan["seed"], plan["id_divisor"], plan["batch"], plan["queries"]),
                         (SEED, 4, 4096, 64))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = recentids.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            count = 64 * ((n + 4095) // 4096)
            self.assertTrue(0 <= int(answer) <= count * (count + 1) // 2)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = recentids.prepare(root)
            self.assertEqual(plan, recentids.STUDY.plan())
            self.assertEqual(set(cases), set(recentids.labels()))
            self.assertEqual(set(recentids.BUILDS), {"gcc-direct", "gcc-mapped", "rust-direct", "rust-mapped"})
            good = [recentids.generate(*sample) for sample in recentids.SAMPLES]
            good.extend(((b"\t0001\vlocal\r\n00\f", b"2080\n"), (b"1 uniform 0", b"2080\n")))
            for args in product((1, 8, 4095, 4096, 4097, 8195), ORDERS, (0, 2**64 - 1)):
                answer = explicit(*generated(*args))
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % answer))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 uniform", b"1 local 1 2", b"1 uniform 1x", b"1 local 1\0",
                        b"1 uniform\xc2\xa01", b"1 local \xff", b"1.0 uniform 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"uniform", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in recentids.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
