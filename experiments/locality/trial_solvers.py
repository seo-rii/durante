"""Check all registered transfer executables on additional untimed, valid inputs."""
import argparse
from itertools import combinations, product
import json
from math import isqrt
from pathlib import Path
from random import Random
from struct import pack
import subprocess
from tempfile import TemporaryDirectory

from . import benchmark, trial_replay, walk_measure as trial
from collect import Invalid, require


SEED = 0x56CB932E
MAX_WORD = (1 << 32) - 1
STUDIES = trial_replay.TRANSFER | trial_replay.EXTENSION | trial_replay.HOLDOUT


def words(*values):
    return pack(f"<{len(values)}I", *values)


def borders(rng):
    def sample(pattern, text):
        return pattern + b"\n" + text + b"\n", sum(text.startswith(pattern, i) for i in range(len(text)))

    yield sample(b"z", b"z")
    yield sample(b"abc", b"ab")
    yield sample(b"aaa", b"aaaaa")
    yield sample(b"abacaba", b"abacabacaba")
    for n in range(1, 17):
        pattern = bytes(rng.choices(b"abc", k=n))
        text = bytes(rng.choices(b"abc", k=3 * n))
        yield sample(pattern, text[:n] + pattern + text[n:])


def fields(rng):
    def sample(numbers):
        line = " ".join(map(str, numbers))
        return f"{len(numbers)}\n{line}\n".encode(), sum(numbers)

    yield sample([0])
    yield sample([99_999_999])
    yield sample([n for k in range(1, 8) for n in (10**k - 1, 10**k)])
    yield sample([99_999_999] * 44)
    for n in range(16):
        yield sample([rng.randrange(10**rng.randint(1, 8)) for _ in range(n + 21)])


def inversions(rng):
    def sample(keys):
        return words(len(keys), *keys), sum(x > y for x, y in combinations(keys, 2))

    yield sample([1])
    yield sample([2, 2, 2])
    yield sample([4, 1, 4, 2])
    yield sample([5, 4, 3, 2, 1])
    for n in range(6, 22):
        yield sample([rng.randint(1, n) for _ in range(n)])


def grids(rng):
    def sample(n, cells):
        # Grow each set of connected coordinates to closure without linear
        # array indices, padding, a traversal queue or a union-find tree.
        land = {divmod(i, n) for i, cell in enumerate(cells) if cell}
        count = 0
        while land:
            count += 1
            area = {land.pop()}
            while True:
                neighbors = {(x + dx, y + dy) for x, y in area
                             for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))}
                new = neighbors & land
                if not new:
                    break
                land -= new
                area |= new
        return words(n) + bytes(cells), count

    yield sample(1, [0])
    yield sample(1, [1])
    yield sample(2, [0, 1, 1, 0])
    yield sample(5, [int(i in (0, 4) or j in (0, 4) or i == j == 2) for i in range(5) for j in range(5)])
    for n in range(6, 22):
        density = rng.random()
        yield sample(n, [rng.random() < density for _ in range(n * n)])


def checksum(minima):
    result = 14695981039346656037
    for value in minima:
        result = ((result ^ value) * 1099511628211) & ((1 << 64) - 1)
    return result


def ranges(rng):
    def sample(a):
        # Include every nonempty interval, in a new order for each array.
        bounds = list(combinations(range(len(a) + 1), 2))
        rng.shuffle(bounds)
        wire = words(len(a), len(bounds), *a, *(v for pair in bounds for v in pair))
        return wire, checksum(min(a[i:j]) for i, j in bounds)

    yield sample([MAX_WORD])
    yield sample([MAX_WORD, 0])
    yield sample([1, 1, 1])
    yield sample([3, 2, 0, MAX_WORD, 0, 2, 3])
    for n in range(8, 24):
        yield sample([rng.getrandbits(32) for _ in range(n)])


def echo_input(signal, taps):
    lines = [f"{len(signal)} {len(taps)}", " ".join(map(str, signal)), " ".join(map(str, taps))]
    return ("\n".join(lines) + "\n").encode()


def convolutions(rng):
    def sample(signal, taps):
        n, m = len(signal), len(taps)
        # Sum each diagonal separately, including the two partial overlaps.
        values = (sum(signal[i] * taps[t - i] for i in range(max(0, t - m + 1), min(n, t + 1)))
                  for t in range(n + m - 1))
        return echo_input(signal, taps), checksum(values)

    yield sample([0], [0])
    yield sample([31], [-31])
    yield sample([1, -2, 3], [4, 5])
    yield sample([-31, 0, 31], [-1])
    yield sample([1], [31, -31] * 304)
    for size in (16, 32, 64, 128, 256):
        taps = [rng.randint(-31, 31) for _ in range(size // 4 + 1)]
        signal = [rng.randint(-31, 31) for _ in range(3 * size // 4 + 1)]
        for n in range(len(signal) - 2, len(signal) + 1):
            yield sample(signal[:n], taps)


def merges(rng):
    def sample(files):
        # Try every partition into the two children of the final merge.
        cost = [0] * (1 << len(files))
        for mask in range(1, len(cost)):
            if mask.bit_count() == 1:
                continue
            splits = []
            left = (mask - 1) & mask
            while left:
                splits.append(cost[left] + cost[mask ^ left])
                left = (left - 1) & mask
            total = sum(x for i, x in enumerate(files) if mask & (1 << i))
            cost[mask] = total + min(splits)
        return f"{len(files)}\n{' '.join(map(str, files))}\n".encode(), cost[-1]

    yield sample([1])
    yield sample([1, 999999])
    yield sample([3, 4, 2, 7])
    yield sample([8, 4, 2, 1, 1])
    for n in range(3, 11):
        yield sample([rng.choice((1, 2, 3, 8, 999999)) for _ in range(n)])
        yield sample([rng.randint(1, 999999) for _ in range(n)])


def dag_input(n, edges):
    lines = "".join(f"{u} {v}\n" for u, v in edges)
    return f"{n} {len(edges)}\n{lines}".encode()


def dags(rng):
    def sample(n, edges):
        # Warshall's recurrence on sets of ordered pairs.
        pairs = set(edges)
        for k in range(n):
            before = [u for u, v in pairs if v == k]
            after = [v for u, v in pairs if u == k]
            pairs.update(product(before, after))
        return dag_input(n, edges), len(pairs)

    yield sample(1, [])
    yield sample(5, [])
    yield sample(8, [(2, 3), (0, 1), (5, 7), (0, 2), (1, 3)])
    yield sample(130, [(64, 127), (63, 64), (0, 63), (127, 128), (128, 129)])
    for n in (2, 3, 4, 7, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 129):
        edges = [e for e in combinations(range(n), 2) if rng.randrange(n) < 4]
        rng.shuffle(edges)
        yield sample(n, edges)


def histograms(rng):
    def sample(bars):
        intervals = combinations(range(len(bars) + 1), 2)
        area = max((j - i) * min(bars[i:j]) for i, j in intervals)
        return f"{len(bars)}\n{' '.join(map(str, bars))}\n".encode(), area

    yield sample([0])
    yield sample([999999])
    yield sample([6, 2, 5, 4, 5, 1, 6])
    yield sample([5, 5, 0, 5, 5, 5])
    for n in range(8, 24):
        yield sample([rng.choice((0, 1, 2, 3, 7, 999999)) for _ in range(n)])


def divisors(rng):
    def common(a, b):
        # Enumerate both factors of the smaller operand, including square roots.
        x, y = sorted((a, b))
        return max(f for d in range(1, isqrt(x) + 1) if x % d == 0
                   for f in (d, x // d) if y % f == 0)

    def sample(pairs):
        lines = "".join(f"{a} {b}\n" for a, b in pairs)
        return f"{len(pairs)}\n{lines}".encode(), sum(i * common(*p) for i, p in enumerate(pairs, 1))

    yield sample([(1, MAX_WORD)])
    yield sample([(120, 36), (7, 35)])
    yield sample([(MAX_WORD, MAX_WORD - 1), (1 << 31, 1 << 30)])
    yield sample([(MAX_WORD, MAX_WORD)] * 2)
    for n in range(3, 19):
        yield sample([(rng.randint(1, MAX_WORD), rng.randint(1, 65536)) for _ in range(n)])


def squares(rng):
    def sample(rows, k):
        h, w = len(rows), len(rows[0])
        best = max(sum(sum(row[j:j+k]) for row in rows[i:i+k]) - 48 * k * k
                   for i, j in product(range(h - k + 1), range(w - k + 1)))
        return f"{h} {w} {k}\n".encode() + b"\n".join(rows) + b"\n", best

    yield sample([b"8", b"3", b"1"], 1)
    yield sample([b"02190"], 1)
    yield sample([b"955", b"819"], 2)
    yield sample([b"9" * 64 + b"0"] * 64, 64)
    for h in range(4, 20):
        w = 23 - h
        rows = [bytes(rng.choices(b"0123456789", k=w)) for _ in range(h)]
        yield sample(rows, rng.randint(1, min(h, w)))


def circles(rng):
    def sample(points, r):
        lines = "".join(f"{x} {y}\n" for x, y in points)
        count = sum((x - u)**2 + (y - v)**2 <= r**2 for (x, y), (u, v) in combinations(points, 2))
        return f"{len(points)} {r}\n{lines}".encode(), count

    yield sample([(-1, 1)], 0)
    yield sample([(1, 2), (-2, 1)] * 2, 0)
    yield sample([(0, 0), (5, 12), (12, 5), (0, -13)], 13)
    # The two long squared distances differ by exactly one.
    yield sample([(-1000000, 0), (1000000, 0), (1000000, 1)], 2000000)
    for n in range(5, 21):
        yield sample([(rng.randint(-30, 30), rng.randint(-30, 30)) for _ in range(n)], rng.randint(1, 60))


def subsets(rng):
    def sample(limit, weights):
        sums = {sum(s) for k in range(1, len(weights) + 1) for s in combinations(weights, k)}
        wire = f"{len(weights)} {limit}\n{' '.join(map(str, weights))}\n".encode()
        return wire, sum(0 < x <= limit for x in sums)

    yield sample(0, [])
    yield sample(0, [0, 1])
    yield sample(64, [32])
    yield sample(65, [1, 63, 64, 65])
    for limit in (1, 2, 31, 32, 33, 62, 63, 66, 126, 127, 128, 129, 191, 192, 193, 65599):
        yield sample(limit, rng.choices((0, 1, 2, 31, 32, 63, 64, 65, limit, 65599), k=10))


SMALL = dict(border=borders, digits=fields, ranking=inversions, islands=grids, range_min=ranges,
             echo=convolutions, bundles=merges, closure=dags, skyline=histograms, divisor=divisors,
             tiles=squares, radius=circles, reach=subsets)


def largest(name):
    """Exercise the public size limits with answers available in closed form."""
    if name == "border":
        pattern = b"a" * 65535 + b"z"
        return pattern + b"\n" + pattern * 64 + b"\n", 64
    if name == "digits":
        n = 1 << 20
        # Eight six-digit fields leave exactly eight bytes for the count and LF.
        wire = b"1048576\n" + b"999999 " * 8 + b"9999999 " * (n - 9) + b"9999999\n"
        require(len(wire) == 8 << 20, "wrong decimal size boundary")
        return wire, 8 * 999999 + (n - 8) * 9999999
    if name == "ranking":
        half = 1 << 17
        return words(2 * half) + words(2 * half) * half + words(1) * half, half**2
    if name == "islands":
        n = 1856
        return words(n) + b"\x01" * (n * n), 1
    if name == "echo":
        # All products on each diagonal agree in sign, alternating with t.
        n, m = 65536, 608
        wire = echo_input([31, -31] * (n // 2), [-31, 31] * (m // 2))
        return wire, checksum((961 if t % 2 else -961) * min(t + 1, m, n + m - 1 - t)
                              for t in range(n + m - 1))
    if name == "bundles":
        # From a perfect tree of height 18, collapse one sibling pair for each excess leaf.
        n = 192000
        wire = f"{n}\n".encode() + b"999999 " * (n - 1) + b"999999\n"
        return wire, 999999 * (18 * n - (2**18 - n))
    if name == "closure":
        # Interleave 256 components with three complete layers of 8, 16 and 8 vertices.
        groups = 256
        edges = [(u * groups + i, v * groups + i) for i in range(groups)
                 for a, b in ((range(8), range(8, 24)), (range(8, 24), range(24, 32)))
                 for u, v in product(a, b)]
        return dag_input(groups * 32, edges), len(edges) + groups * 8 * 8
    if name == "skyline":
        n = 262144
        return f"{n}\n".encode() + b"999999 " * (n - 1) + b"999999\n", 999999 * n
    if name == "divisor":
        n = 65536
        wire = f"{n}\n".encode() + b"4294967295 4294967295\n" * n
        return wire.ljust((2 << 20) - 1) + b"\n", MAX_WORD * n * (n + 1) // 2
    if name == "tiles":
        # Only the final square contains all the nines.
        empty = b"0" * 4096 + b"\n"
        suffix = b"0" * 4032 + b"9" * 64 + b"\n"
        return b"256 4096 64\n" + empty * 192 + suffix * 64, 9 * 64**2
    if name == "radius":
        # Even the two opposite corners are within the maximum radius.
        points = b"-1000000 -1000000\n1000000 1000000\n" * 2048
        return b"4096 3000000\n" + points, 4096 * 4095 // 2
    if name == "reach":
        # The powers of two cover [0, 65535]. Another 64 extends it to the limit.
        weights = [1 << i for i in range(16)] + [65599] + [64] * 431
        return f"448 65599\n{' '.join(map(str, weights))}\n".encode(), 65599
    require(name == "range_min", "unknown transfer problem")
    n, q = 524288, 250000
    values = words(MAX_WORD) * (n - 1) + words(0)
    bounds = words(0, n, 0, n - 1, n - 1, n, 0, 1) * (q // 4)
    return words(n, q) + values + bounds, checksum((0, MAX_WORD, 0, MAX_WORD) * (q // 4))


def check_output(binary, data, answer, label):
    expected = f"{answer}\n".encode()
    try:
        result = subprocess.run([binary], input=data, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired as exc:
        raise Invalid(f"{label} exceeded the solver check timeout") from exc
    require(result.returncode == 0, f"{label} exited with {result.returncode}")
    require(not result.stderr, f"{label} wrote to stderr")
    require(result.stdout == expected, f"{label} expected {expected!r}, got {result.stdout[:80]!r}")


def check_problem(name, study):
    plan = study.plan()
    registered = {s["stdin"] for s in plan["samples"].values()}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        built, _ = trial.prepare(root, plan["sources"], study.commands, ())
        require(built["sources"] == plan["sources"] and built["builds"] == plan["builds"],
                f"{name} differs from the registered sources or executables")
        samples = list(SMALL[name](Random(SEED)))
        samples.append(largest(name))
        inputs = [benchmark.sha(data) for data, _ in samples]
        require(len(set(inputs)) == len(samples) and registered.isdisjoint(inputs),
                f"{name} repeated an input")
        for index, (data, answer) in enumerate(samples):
            for build in study.commands:
                check_output(root / build, data, answer, f"{name}/{build}/{index}")
    return dict(registration=study.registration, builds=len(study.commands), inputs=len(inputs),
                executions=len(inputs) * len(study.commands),
                inputs_sha256=trial.model.fingerprint(inputs))


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    scores = {name: check_problem(name, study) for name, study in STUDIES.items()}
    print(json.dumps(dict(seed=SEED, problems=scores), indent=2))


if __name__ == "__main__":
    main()
