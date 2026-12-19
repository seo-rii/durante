"""CPU-intensive pairs with deterministic text inputs and small reference answers.

pack returns the most valuable feasible subset. radius counts unordered pairs
at Euclidean distance at most the threshold. routes uses a directed adjacency
matrix of single digits (0 means no edge), with a cycle through all vertices.
poly multiplies two length-n coefficient arrays modulo 2**32. For routes and
poly the complete row-major or low-degree-first result is folded into a u64.
"""
from itertools import combinations
from random import Random


SIZES = {
    "pack": (1080, 1200, 1360, 1520),
    "radius": (12_000, 14_800, 17_600, 20_400),
    "routes": (470, 540, 610, 680),
    "poly": (20_480, 22_528, 24_576, 26_624),
}

ALGORITHMS = {
    "pack": ("weight_dp", "value_dp"),
    "radius": ("all_pairs", "sweep_x"),
    "routes": ("floyd_warshall", "dijkstra"),
    "poly": ("schoolbook", "karatsuba"),
}


def controls():
    """Small brute-force checks including the convolution recursion boundary."""
    sizes = {
        "pack": (1, 2, 3, 8, 13),
        "radius": (1, 2, 5, 31, 64),
        "routes": (1, 2, 3, 9, 17),
        "poly": (1, 2, 192, 194, 388),
    }
    for task, lengths in sizes.items():
        for n, seed in zip(lengths, (1, 73, 13, 2**31, 2**32 - 1), strict=True):
            for variant in (0, 1):
                yield task, n, variant, seed


def make(task: str, n: int, variant: int, seed: int) -> bytes:
    """Generate all problem data before launching the solver."""
    if task not in SIZES or type(n) is not int or not 1 <= n <= SIZES[task][-1]:
        raise ValueError("invalid task or size")
    if type(variant) is not int or variant not in (0, 1):
        raise ValueError("invalid variant")
    if type(seed) is not int or not 1 <= seed < 2**32:
        raise ValueError("invalid seed")
    rng = Random(seed)

    if task == "pack":
        items = [(rng.randrange(1, 601), rng.randrange(1, 201)) for _ in range(n)]
        if variant:
            items = [(v, w) for w, v in items]
        capacity = sum(w for w, _ in items) * 2 // 3
        text = f"pack {n} {capacity}\n" + "".join(f"{w} {v}\n" for w, v in items)
    elif task == "radius":
        # Rotate a long thin point cloud without changing the correct count.
        rows = [f"radius {n} 10000\n"]
        for _ in range(n):
            x, y = rng.randrange(50_000), rng.randrange(10_000)
            if variant:
                x, y = y, x
            rows.append(f"{x} {y}\n")
        text = "".join(rows)
    elif task == "routes":
        # The same edges and costs are retained when increasing graph density.
        cutoff = 225 if variant else 9
        table = bytes(49 + i % 9 if i < cutoff else 48 for i in range(256))
        rows = [f"routes {n}\n".encode()]
        for i in range(n):
            row = bytearray(rng.getrandbits(8 * n).to_bytes(n, "little").translate(table))
            row[(i + 1) % n] = 49 + rng.randrange(9)
            row[i] = 48
            rows.append(bytes(row) + b"\n")
        return b"".join(rows)
    else:
        # A dense polynomial or a sparse signal convolved with the same filter.
        a = [rng.getrandbits(32) for _ in range(n)]
        b = [rng.getrandbits(32) for _ in range(n)]
        if variant:
            a = [v if rng.randrange(5) == 0 else 0 for v in a]
        text = f"poly {n}\n" + " ".join(map(str, a)) + "\n" + " ".join(map(str, b)) + "\n"
    return text.encode("ascii")


def _digest(values):
    result = 14695981039346656037
    for word in values:
        result = ((result ^ word) * 1099511628211) & (2**64 - 1)
    return result


def oracle(raw: bytes) -> int:
    """Solve tiny inputs using enumeration, Bellman-Ford and exact arithmetic."""
    task, size, *data = raw.split()
    n = int(size)
    if task == b"pack":
        capacity = int(data[0])
        tokens = iter(map(int, data[1:]))
        items = list(zip(tokens, tokens, strict=True))
        best = 0
        for k in range(n + 1):
            for subset in combinations(items, k):
                if sum(w for w, _ in subset) <= capacity:
                    best = max(best, sum(v for _, v in subset))
        return best
    if task == b"radius":
        threshold = int(data[0]) ** 2
        tokens = iter(map(int, data[1:]))
        points = zip(tokens, tokens, strict=True)
        return sum((x - a)**2 + (y - b)**2 <= threshold
                   for (x, y), (a, b) in combinations(points, 2))
    if task == b"routes":
        edges = [(i, j, w - 48) for i, row in enumerate(data)
                 for j, w in enumerate(row) if w != 48]
        results = []
        for source in range(n):
            dist = [10 * n] * n
            dist[source] = 0
            for _ in range(n - 1):
                for u, v, w in edges:
                    dist[v] = min(dist[v], dist[u] + w)
            results.extend(dist)
        return _digest(results)
    if task == b"poly":
        a, b = list(map(int, data[:n])), list(map(int, data[n:]))
        coefficients = [0] * (2 * n - 1)
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                coefficients[i + j] += x * y
        return _digest(c % 2**32 for c in coefficients)
    raise ValueError(task)
