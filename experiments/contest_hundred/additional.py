"""Independent inputs and oracles for six standard contest algorithms."""

from bisect import bisect_left
from heapq import heappop, heappush
from math import isqrt


def mst(rng, level):
    n = (800, 2500, 6500, 12000, 18500)[level]
    edges = [(v, rng.randrange(v), rng.randrange(-5000, 5000)) for v in range(1, n)]
    for _ in range((1 + level) * n):
        a = rng.randrange(n)
        edges.append((a, (a + rng.randrange(1, n)) % n, rng.randrange(-50, 500)))
    rng.shuffle(edges)
    graph = [[] for _ in range(n)]
    for a, b, w in edges:
        graph[a].append((w, b))
        graph[b].append((w, a))
    # Prim grows a connected tree; the submission sorts edges and unions components.
    total = 0
    visited = set()
    heap = [(0, 0)]
    while heap and len(visited) < n:
        cost, node = heappop(heap)
        if node not in visited:
            visited.add(node)
            total += cost
            for arc in graph[node]:
                if arc[1] not in visited:
                    heappush(heap, arc)
    assert len(visited) == n
    return f"{n} {len(edges)}\n" + "".join(f"{a} {b} {w}\n" for a, b, w in edges), f"{total}\n"


def lis(rng, level):
    n = (2000, 8000, 25000, 56000, 100000)[level]
    spread = (8, 1000, 12500, 5000, 500000)[level]
    slope = (0, -1, 1, 3, 0)[level]
    values = [slope * i + rng.randrange(-spread, spread + 1) for i in range(n)]
    rank = {v: i + 1 for i, v in enumerate(sorted(set(values)))}
    # Range-maximum DP on compressed values, independent of the tails method.
    best = [0] * (len(rank) + 1)
    for v in values:
        i = rank[v] - 1
        length = 1
        while i:
            length = max(length, best[i] + 1)
            i -= i & -i
        i = rank[v]
        while i < len(best):
            best[i] = max(best[i], length)
            i += i & -i
    return f"{n}\n" + " ".join(map(str, values)) + "\n", f"{max(best)}\n"


def scheduling(rng, level):
    n = (1234, 4720, 14001, 38192, 75000)[level]
    width = (5, 17, 200, 800, 23)[level]
    intervals = []
    for _ in range(n):
        start = rng.randrange(n * 4)
        intervals.append((start, start + rng.randint(1, width)))
    ordered = sorted(intervals)
    starts = [a for a, _ in ordered]
    best = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        best[i] = max(best[i + 1], 1 + best[bisect_left(starts, ordered[i][1])])
    return f"{n}\n" + "".join(f"{a} {b}\n" for a, b in intervals), f"{best[0]}\n"


def matching(rng, level):
    n = (75, 150, 220, 360, 540)[level]
    left = list(range(n))
    right = list(range(n))
    rng.shuffle(left)
    rng.shuffle(right)
    size = n * (level + 3) // (level + 4)
    split = size // 2
    # The planted disjoint pairs and a vertex cover have the same size,
    # proving optimality independently of the submission's augmenting paths.
    pairs = set(zip(left[:size], right[:size]))
    for _ in range(n * (8 + 4 * level)):
        if rng.randrange(2):
            pairs.add((rng.choice(left[:split]), rng.randrange(n)))
        else:
            pairs.add((rng.randrange(n), rng.choice(right[split:size])))
    edges = sorted(pairs)
    rng.shuffle(edges)
    return f"{n} {n} {len(edges)}\n" + "".join(f"{a} {b}\n" for a, b in edges), f"{size}\n"


def sieve(rng, level):
    n = (70000, 190000, 400000, 780000, 1350000)[level] + rng.randrange(900)
    # Count primes on the O(sqrt(n)) distinct quotients floor(n/i).
    quotients = sorted({n // i for i in range(1, isqrt(n) + 1)} | set(range(1, isqrt(n) + 1)), reverse=True)
    counts = {v: v - 1 for v in quotients}
    for p in range(2, isqrt(n) + 1):
        if counts[p] > counts[p - 1]:
            previous = counts[p - 1]
            for v in quotients:
                if v < p * p:
                    break
                counts[v] -= counts[v // p] - previous
    return f"{n}\n", f"{counts[n]}\n"


def convolution(rng, level):
    n, m = ((511, 33), (701, 1207), (2100, 1900), (3900, 4000), (6600, 5400))[level]
    a = [rng.randrange(1024) for _ in range(n)]
    b = [rng.randrange(1024) for _ in range(m)]
    if level == 2:
        a[::2] = [0] * ((n + 1) // 2)
    # Multiply packed coefficients as integers with enough space for zero carries.
    width = (max(a) * max(b) * min(n, m)).bit_length() // 8 + 1
    def packed(values):
        return int.from_bytes(b"".join(v.to_bytes(width, "little") for v in values), "little")
    digits = (packed(a) * packed(b)).to_bytes(width * (n + m - 1), "little")
    out = [int.from_bytes(digits[i:i + width], "little") for i in range(0, len(digits), width)]
    return f"{n} {m}\n" + " ".join(map(str, a)) + "\n" + " ".join(map(str, b)) + "\n", " ".join(map(str, out)) + "\n"
