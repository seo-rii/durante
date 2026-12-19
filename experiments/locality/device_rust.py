"""Text inputs and independent small references for the Rust CPU comparisons.

Jumps and reach fold all per-square costs or per-source counts into a u64.
Overlap sums pairwise intersection lengths of half-open intervals. Zerosum
counts nonempty contiguous subarrays. The graph uses topological vertex IDs.
"""

from itertools import combinations

SIZES = {
    "jumps": (60_000, 90_000, 180_000, 360_000),
    "overlap": (20_000, 30_000, 60_000, 120_000),
    "zerosum": (60_000, 90_000, 180_000, 360_000),
    "reach": (550, 700, 1000, 1400),
}

ALGORITHMS = {
    "jumps": ("deque", "heap"),
    "overlap": ("difference", "sweep"),
    "zerosum": ("hash", "sort"),
    "reach": ("bitset", "bfs"),
}


def controls():
    """Cover singletons, window eviction, bitset word boundaries and extreme seeds."""
    sizes = {
        "jumps": (1, 2, 67, 68, 135),
        "overlap": (1, 2, 7, 16, 37),
        "zerosum": (1, 2, 7, 32, 97),
        "reach": (1, 2, 63, 64, 65),
    }
    for task, lengths in sizes.items():
        for n, seed in zip(lengths, (1, 73, 13, 2**31, 2**32 - 1), strict=True):
            for variant in (0, 1):
                yield task, n, variant, seed


def make(task: str, n: int, variant: int, seed: int) -> bytes:
    """Use one xorshift32 stream. Only the resulting text reaches the solver."""
    if task not in SIZES or type(n) is not int or not 1 <= n <= SIZES[task][-1]:
        raise ValueError("invalid task or size")
    if type(variant) is not int or variant not in (0, 1):
        raise ValueError("invalid variant")
    if type(seed) is not int or not 1 <= seed < 2**32:
        raise ValueError("invalid seed")

    def draw():
        nonlocal seed
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        return seed

    if task == "jumps":
        # Nonnegative prices vs alternating runs of discounts and costs.
        prices = []
        for i in range(n):
            price = draw() % 1000
            if variant and (i // 32) % 2 == 0:
                price = -price
            prices.append(str(price))
        text = f"jumps {n} {min(n, 67)}\n" + " ".join(prices) + "\n"
    elif task == "overlap":
        # Scattered short bookings vs bookings aligned to a shared calendar.
        horizon = 64 * n
        rows = [f"overlap {n} {horizon}\n"]
        for _ in range(n):
            if variant:
                left = (draw() % 1024) * horizon // 1024
                width = (1 + draw() % 8) * max(1, horizon // 1024)
            else:
                left = draw() % horizon
                width = 1 + draw() % 512
            rows.append(f"{left} {min(horizon, left + width)}\n")
        text = "".join(rows)
    elif task == "zerosum":
        # A wide random walk vs adjacent cancelling pairs with many ties.
        if variant:
            values = []
            for _ in range((n + 1) // 2):
                value = 1 + draw() % 32
                values.extend((value, -value))
            del values[n:]
        else:
            values = [draw() % 1999 - 999 for _ in range(n)]
        text = f"zerosum {n}\n" + " ".join(map(str, values)) + "\n"
    else:
        # Same edge budget for a general DAG and a depth-one bipartite DAG.
        m = 0 if n == 1 else max(1, n * (n - 1) // 12)
        split = n // 2
        edges = {}
        while len(edges) < m:
            if variant:
                u, v = draw() % split, split + draw() % (n - split)
            else:
                u, v = draw() % n, draw() % n
                if u == v:
                    continue
                if u > v:
                    u, v = v, u
            edges[u, v] = None
        text = f"reach {n} {m}\n" + "".join(f"{u} {v}\n" for u, v in edges)
    return text.encode("ascii")


def _digest(values):
    result = 0
    for value in values:
        result = (result * 1_000_003 + value) % (1 << 64)
    return result


def oracle(raw: bytes) -> int:
    """Compute one answer for a small control using direct definitions."""
    task, size, *rest = raw.split()
    n = int(size)
    if n < 1:
        raise ValueError("invalid size")
    data = list(map(int, rest))
    if task == b"jumps":
        k, *prices = data
        if len(prices) != n or not 1 <= k <= n:
            raise ValueError("invalid jump board")
        costs = [0]
        for price in prices:
            costs.append(price + min(costs[-k:]))
        return _digest(costs[1:])
    if task == b"overlap":
        horizon, *points = data
        intervals = list(zip(points[::2], points[1::2], strict=True))
        if len(intervals) != n or any(not 0 <= a < b <= horizon for a, b in intervals):
            raise ValueError("invalid bookings")
        return sum(max(0, min(b, d) - max(a, c))
                   for (a, b), (c, d) in combinations(intervals, 2))
    if task == b"zerosum":
        if len(data) != n:
            raise ValueError("invalid sequence")
        count = 0
        for start in range(n):
            total = 0
            for value in data[start:]:
                total += value
                count += total == 0
        return count
    if task == b"reach":
        m, *points = data
        if len(points) != 2 * m:
            raise ValueError("invalid edge count")
        rows = [{i} for i in range(n)]
        for u, v in zip(points[::2], points[1::2], strict=True):
            if not 0 <= u < v < n:
                raise ValueError("invalid directed edge")
            rows[u].add(v)
        # Warshall's algorithm, allowing one more intermediate at a time.
        for mid in range(n):
            for row in rows:
                if mid in row:
                    row.update(rows[mid])
        return _digest(map(len, rows))
    raise ValueError("unknown task")
