"""Compare streaming pair counts with explicit pairs and grouped requests."""
from collections import Counter
from hashlib import sha256
from itertools import combinations, product, repeat
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import bucketpairs
from collect import Invalid


N = 2097152
SEED = 0x91CB4671A50DFE23
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    buckets = [draw(max(1, n // 8)) for _ in range(n)]
    requests = []
    for i in range(n):
        start = i - i % 1024 if order == "local" else 0
        end = min(start + 1024, n) if order == "local" else n
        requests.append(start + draw(end - start))
    return buckets, requests


def grouped(buckets, requests):
    hits = Counter(buckets[key] for key in requests)
    return sum(count * (count - 1) // 2 for count in hits.values())


class BucketPairs(TestCase):
    def test_repeated_keys_and_distinct_keys_in_one_bucket(self):
        self.assertEqual(bucketpairs.count_pairs([0, 0, 1], [0, 1, 1, 2, 2]), 4)
        for n in range(1, 5):
            for buckets in product(range(3), repeat=n):
                for requests in product(range(n), repeat=n):
                    pairs = sum(buckets[i] == buckets[j] for i, j in combinations(requests, 2))
                    self.assertEqual(bucketpairs.count_pairs(buckets, requests), pairs, (buckets, requests))

    def test_draw_order_partial_blocks_and_cross_block_matches(self):
        sizes = (1, 2, 7, 8, 15, 16, 17, 1023, 1024, 1025, 1037, 2047, 2048, 2049)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            buckets, requests = bucketpairs.stream(*args)
            self.assertEqual((list(buckets), list(requests)), expected, args)
            self.assertEqual(bucketpairs.solve(*args), grouped(*expected), args)
        buckets, local = bucketpairs.stream(2049, "local", SEED)
        same, other = bucketpairs.stream(2049, "global", SEED)
        self.assertEqual(buckets, same)
        self.assertNotEqual(local, other)
        self.assertTrue(all(i // 1024 == key // 1024 for i, key in enumerate(local)))
        self.assertEqual(local[-1], 2048)
        separate = sum(grouped(buckets, local[i:i + 1024]) for i in range(0, 2049, 1024))
        self.assertGreater(bucketpairs.count_pairs(buckets, local), separate)

    def test_wide_total_for_a_single_bucket(self):
        expected = N * (N - 1) // 2
        self.assertTrue(2**40 < expected < 2**41)
        self.assertEqual(bucketpairs.count_pairs([0], repeat(0, N)), expected)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                bucketpairs.solve(*args)
        for sample in ((16384.0, "global"), (1024, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                bucketpairs.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(bucketpairs.SAMPLES, samples)
        self.assertEqual(bucketpairs.METHODS, ("direct", "aggregated"))
        self.assertEqual(len(set(bucketpairs.labels())), 32)
        plan = bucketpairs.STUDY.plan()
        self.assertEqual((plan["seed"], plan["bucket_divisor"], plan["block"]), (SEED, 8, 1024))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = bucketpairs.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) <= n * (n - 1) // 2)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = bucketpairs.prepare(root)
            self.assertEqual(plan, bucketpairs.STUDY.plan())
            self.assertEqual(set(cases), set(bucketpairs.labels()))
            self.assertEqual(set(bucketpairs.BUILDS),
                             {"gcc-direct", "gcc-aggregated", "rust-direct", "rust-aggregated"})
            good = [bucketpairs.generate(*sample) for sample in bucketpairs.SAMPLES]
            good.extend(((b"\t0001\vglobal\r\n00\f", b"0\n"), (b"7 local 0", b"21\n")))
            for args in product((1, 8, 15, 16, 1023, 1024, 1025, 1037, 2049), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % grouped(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in bucketpairs.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
