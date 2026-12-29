"""Check expiry decisions against a badge table and both compiled methods."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import badgeexpiry
from collect import Invalid


N = 2_097_152
SEED = 0xD796E30FCBA54861
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    expiry = [draw(n + 1) for _ in range(0, n, 7)]
    offices = [draw(len(expiry)) for _ in range(n)]
    requests = []
    for i in range(n):
        first = (i // 768) * 768 if order == "local" else 0
        end = min(first + 768, n) if order == "local" else n
        requests.append(first + draw(end - first))
    return expiry, offices, requests


def rejected(expiry, offices, requests):
    by_badge = [expiry[office] for office in offices]
    accepted = sum(1 for i, badge in enumerate(requests) if i < by_badge[badge])
    return len(requests) - accepted


class BadgeExpiry(TestCase):
    def test_expiry_is_exclusive_and_a_badge_can_expire_between_requests(self):
        self.assertEqual(badgeexpiry.denials([0], [0], [0]), 1)
        self.assertEqual(badgeexpiry.denials([3], [0], [0, 0, 0]), 0)
        self.assertEqual(badgeexpiry.denials([2], [0, 0], [0, 1, 1, 0]), 2)
        for expiry in product(range(4), repeat=2):
            for offices in product(range(2), repeat=3):
                for requests in product(range(3), repeat=3):
                    self.assertEqual(badgeexpiry.denials(expiry, offices, requests),
                                     rejected(expiry, offices, requests))

    def test_office_rounding_block_edges_and_unsigned_seed_limits(self):
        sizes = (1, 2, 6, 7, 8, 13, 14, 15, 767, 768, 769, 1535, 1536, 1537)
        for args in product(sizes, ORDERS, (0, 1, SEED, 2**64 - 1)):
            expected = generated(*args)
            self.assertEqual(tuple(map(list, badgeexpiry.stream(*args))), expected, args)
            self.assertEqual(badgeexpiry.solve(*args), rejected(*expected), args)

    def test_local_requests_use_aligned_blocks_and_leave_the_assignment_unchanged(self):
        n = 1537
        expiry, offices, local = badgeexpiry.stream(n, "local", SEED)
        times, links, wide = badgeexpiry.stream(n, "global", SEED)
        self.assertEqual((expiry, offices), (times, links))
        self.assertTrue(all(i // 768 == badge // 768 for i, badge in enumerate(local)))
        self.assertTrue(any(i // 768 != badge // 768 for i, badge in enumerate(wide)))
        self.assertEqual(local[-1], 1536)
        self.assertLess(len(set(local)), n)
        self.assertEqual(badgeexpiry.solve(769, "local", 0), 432)
        self.assertEqual(badgeexpiry.solve(769, "global", 0), 438)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                badgeexpiry.solve(*args)
        for sample in ((16384.0, "global"), (768, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                badgeexpiry.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(badgeexpiry.SAMPLES, samples)
        self.assertEqual(badgeexpiry.METHODS, ("direct", "mapped"))
        self.assertEqual(len(set(badgeexpiry.labels())), 32)
        plan = badgeexpiry.STUDY.plan()
        self.assertEqual((plan["seed"], plan["office_divisor"], plan["block"]), (SEED, 7, 768))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = badgeexpiry.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) <= n)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = badgeexpiry.prepare(root)
            self.assertEqual(plan, badgeexpiry.STUDY.plan())
            self.assertEqual(set(cases), set(badgeexpiry.labels()))
            self.assertEqual(set(badgeexpiry.BUILDS), {"gcc-direct", "gcc-mapped", "rust-direct", "rust-mapped"})
            good = [badgeexpiry.generate(*sample) for sample in badgeexpiry.SAMPLES]
            good.extend(((b"\t0019\vlocal\r\n01\f", b"9\n"), (b"23 global 0", b"15\n")))
            good.extend(((b"1 local 2", b"0\n"), (b"8 global 2", b"2\n")))
            for args in product((1, 6, 7, 8, 767, 768, 769, 1537), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % rejected(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in badgeexpiry.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
