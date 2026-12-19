"""Small independent checks for the paired native solvers. Some searches are exhaustive."""
from collections import Counter
from itertools import combinations


def controls():
    # kmer includes matches at both starts of an 11-symbol text and a
    # duplicated matching pattern. The two LIS values at seed 2124 tie.
    cases = {
        "merge": ((1, 1), (2, 7), (3, 2**31), (6, 19), (7, 2**32 - 1)),
        "mst": ((1, 9), (2, 1), (3, 13), (5, 2**32 - 1), (6, 37)),
        "kmer": ((9, 1), (10, 344), (11, 421), (84, 2051), (810, 2751)),
        "subsets": ((1, 1), (2, 2**31), (3, 7), (6, 17), (8, 2**32 - 1)),
        "lis": ((1, 1), (2, 2124), (4, 3), (8, 2**32 - 1), (12, 29)),
        "inverse": ((1, 1), (2, 2**31), (3, 7), (11, 2**32 - 1), (101, 13)),
    }
    for task, inputs in cases.items():
        for n, seed in inputs:
            yield task, n, seed


def _merge(lengths):
    if len(lengths) == 1:
        return 0
    costs = []
    for triple in combinations(range(len(lengths)), 3):
        joined = sum(lengths[i] for i in triple)
        remaining = [v for i, v in enumerate(lengths) if i not in triple]
        costs.append(joined + _merge(remaining + [joined]))
    return min(costs)


def _connected(n, edges):
    reached = {0}
    for _ in range(n - 1):
        for u, v, _weight in edges:
            if u in reached or v in reached:
                reached.update((u, v))
    return len(reached) == n


def answer(task, n, seed):
    """Compute one answer for a small input from controls()."""
    def draw():
        nonlocal seed
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        return seed

    if task == "merge":
        lengths = [1 + draw() % 1_000_000 for _ in range(n)]
        if n % 2 == 0:
            lengths.append(0)
        return _merge(lengths)
    if task == "mst":
        edges = [(i - 1, i, 1 + draw() % 1_000_000) for i in range(1, n)]
        edges.extend((draw() % n, draw() % n, 1 + draw() % 1_000_000) for _ in range(2 * n))
        return min(sum(w for _, _, w in tree) for tree in combinations(edges, n - 1) if _connected(n, tree))
    if task == "kmer":
        counts = Counter(bytes(draw() % 4 for _ in range(10)) for _ in range(4096))
        text = bytes(draw() % 4 for _ in range(n))
        return sum(counts[text[i:i + 10]] for i in range(n - 9))
    if task == "subsets":
        values = [draw() % 16 for _ in range(1 << n)]
        totals = (sum(v for i, v in enumerate(values) if i & mask == i) for mask in range(1 << n))
        return sum(total**2 for total in totals) % (1 << 64)
    if task == "lis":
        values = [draw() % 65536 for _ in range(n)]
        return max(size for size in range(1, n + 1) for seq in combinations(values, size)
                   if all(x < y for x, y in zip(seq, seq[1:])))
    if task == "inverse":
        p = 1_000_000_007
        return sum(pow(1 + draw() % (p - 1), -1, p) for _ in range(n)) % p
    raise ValueError("unknown solver task")
