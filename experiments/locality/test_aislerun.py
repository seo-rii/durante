"""Check visit permutations, uninterrupted runs and both compiled methods."""
from hashlib import sha256
from itertools import groupby, permutations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import aislerun
from collect import Invalid


N = 2_097_152
SEED = 0x39E486FAD30C72B5
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    statuses = [draw(8) for _ in range(0, n, 9)]
    classes = [draw(len(statuses)) for _ in range(n)]
    visits = []
    width = 320 if order == "local" else n
    for start in range(0, n, width):
        # Select the last visit first, replacing each selection with
        # the final remaining candidate. The sole survivor needs no draw.
        pool = list(range(start, min(start + width, n)))
        selected = []
        while len(pool) > 1:
            index = draw(len(pool))
            selected.append(pool[index])
            pool[index] = pool[-1]
            pool.pop()
        visits.extend(pool)
        visits.extend(reversed(selected))
    return statuses, classes, visits


def longest(statuses, classes, visits):
    active = [statuses[c] > 0 for c in classes]
    runs = groupby(active[shelf] for shelf in visits)
    return max((len(list(group)) for enabled, group in runs if enabled), default=0)


class AisleRun(TestCase):
    def test_all_zero_all_active_and_mixed_statuses(self):
        self.assertEqual(aislerun.solve(1, "global", 0), 0)
        self.assertEqual(aislerun.solve(19, "local", 1), 19)
        statuses = [0, 1, 7]
        for classes in product(range(3), repeat=4):
            for visits in permutations(range(4)):
                self.assertEqual(aislerun.longest(statuses, classes, visits),
                                 longest(statuses, classes, visits), (classes, visits))

    def test_class_rounding_last_block_and_seed_limits(self):
        sizes = (1, 2, 8, 9, 10, 17, 18, 19, 319, 320, 321, 322, 639, 640, 641, 1025)
        for args in product(sizes, ORDERS, (0, 1, SEED, 2**64 - 1)):
            expected = generated(*args)
            tables = aislerun.stream(*args)
            self.assertEqual(tuple(table.itemsize for table in tables), (1, 4, 4))
            self.assertEqual(tuple(map(list, tables)), expected, args)
            self.assertEqual(aislerun.solve(*args), longest(*expected), args)

    def test_global_and_local_visit_each_shelf_once(self):
        n = 1025
        statuses, classes, local = aislerun.stream(n, "local", SEED)
        other, links, wide = aislerun.stream(n, "global", SEED)
        self.assertEqual((statuses, classes), (other, links))
        for visits in (local, wide):
            self.assertEqual(sorted(visits), list(range(n)))
        self.assertTrue(all(i // 320 == v // 320 for i, v in enumerate(local)))
        self.assertTrue(any(i // 320 != v // 320 for i, v in enumerate(wide)))

    def test_run_crosses_shuffle_boundary(self):
        statuses, classes, visits = generated(641, "local", 0)
        separate = [longest(statuses, classes, visits[i:i + 320]) for i in range(0, 641, 320)]
        self.assertEqual(max(separate), 23)
        self.assertEqual(longest(statuses, classes, visits), 30)
        self.assertEqual(aislerun.solve(641, "local", 0), 30)
        self.assertEqual(aislerun.solve(641, "global", 0), 23)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                aislerun.solve(*args)
        for sample in ((16384.0, "global"), (320, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                aislerun.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(aislerun.SAMPLES, samples)
        self.assertEqual(aislerun.METHODS, ("direct", "mapped"))
        self.assertEqual(len(set(aislerun.labels())), 32)
        plan = aislerun.STUDY.plan()
        self.assertEqual((plan["seed"], plan["class_divisor"], plan["statuses"], plan["block"]),
                         (SEED, 9, 8, 320))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = aislerun.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) <= n)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = aislerun.prepare(root)
            self.assertEqual(plan, aislerun.STUDY.plan())
            self.assertEqual(set(cases), set(aislerun.labels()))
            self.assertEqual(set(aislerun.BUILDS), {"gcc-direct", "gcc-mapped", "rust-direct", "rust-mapped"})
            good = [aislerun.generate(*sample) for sample in aislerun.SAMPLES]
            good.extend(((b"\t00641\vlocal\r\n00\f", b"30\n"), (b"641 global 0", b"23\n")))
            for args in product((1, 8, 9, 10, 319, 320, 321, 639, 640, 641), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % longest(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in aislerun.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
