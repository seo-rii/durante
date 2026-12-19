"""Text inputs and small independent references for memory-sensitive Rust tasks.

Sieve counts primes in a half-open interval. Matrix and cycle fold all
answers, respectively in row-major and start-vertex order, into a u64.
LCS returns the length of a longest common subsequence.
"""
from itertools import combinations
from math import isqrt
from random import Random


SIZES = {
    "sieve": (2_000_000, 5_000_000, 10_000_000, 20_000_000),
    "matrix": (128, 256, 384, 512),
    "cycle": (24_000, 56_000, 112_000, 180_000),
    "lcs": (1536, 2304, 3456, 5184),
}

ALGORITHMS = {
    "sieve": ("full_sieve", "segmented_sieve"),
    "matrix": ("row_column", "transposed"),
    "cycle": ("one_start", "all_starts"),
    "lcs": ("full_table", "two_rows"),
}


def controls():
    """Cover the sieve segment boundary and walks shorter and longer than one lap."""
    sizes = {
        "sieve": (1, 49, 32767, 32768, 32769),
        "matrix": (1, 2, 5, 16, 17),
        "cycle": (1, 3, 127, 128, 129),
        "lcs": (1, 2, 5, 8, 11),
    }
    for task, lengths in sizes.items():
        for n, seed in zip(lengths, (1, 73, 13, 2**31, 2**32 - 1), strict=True):
            for variant in (0, 1):
                yield task, n, variant, seed


def make(task: str, n: int, variant: int, seed: int) -> bytes:
    if task not in SIZES or type(n) is not int or not 1 <= n <= SIZES[task][-1]:
        raise ValueError("invalid task or size")
    if type(variant) is not int or variant not in (0, 1):
        raise ValueError("invalid variant")
    if type(seed) is not int or not 1 <= seed < 2**32:
        raise ValueError("invalid seed")
    rng = Random(seed)
    if task == "sieve":
        return f"sieve {n} {1 + variant * n}\n".encode("ascii")
    if task == "matrix":
        # Leave A unchanged. In B keep the same diagonal in both variants.
        rows = [rng.choices("0123456789", k=n) for _ in range(2 * n)]
        if variant:
            for i in range(n):
                value = rows[n + i][i]
                rows[n + i] = ["0"] * n
                rows[n + i][i] = value
        text = f"matrix {n}\n" + "".join("".join(row) + "\n" for row in rows)
    elif task == "cycle":
        # Relabel one directed cycle. Both encodings contain every ID once.
        order = list(range(n))
        if variant:
            rng.shuffle(order)
        successors = [0] * n
        for i, vertex in enumerate(order):
            successors[order[i - 1]] = vertex
        text = f"cycle {n} 128\n" + " ".join(map(str, successors)) + "\n"
    else:
        alphabet = "abcdefghijklmnopqrstuvwxyz" if variant else "ab"
        text = f"lcs {n}\n" + "".join("".join(rng.choices(alphabet, k=n)) + "\n" for _ in range(2))
    return text.encode("ascii")


def _digest(values):
    result = 14695981039346656037
    for word in values:
        result = ((result ^ word) * 1099511628211) & (2**64 - 1)
    return result


def oracle(raw: bytes) -> int:
    """Use trial division, exact products, cycle positions and subsequence enumeration."""
    task, size, *data = raw.split()
    n = int(size)
    if task == b"sieve":
        start = int(data[0])
        return sum(all(x % p for p in range(2, isqrt(x) + 1)) for x in range(max(2, start), start + n))
    if task == b"matrix":
        a, b = data[:n], data[n:]
        product = [0] * (n * n)
        for i, row in enumerate(a):
            for k, x in enumerate(row):
                for j, y in enumerate(b[k]):
                    product[n * i + j] += (x - 48) * (y - 48)
        return _digest(product)
    if task == b"cycle":
        steps, *successors = map(int, data)
        order = [0]
        for _ in range(n - 1):
            order.append(successors[order[-1]])
        if len(set(order)) != n or successors[order[-1]] != 0:
            raise ValueError("expected one directed cycle")
        positions = {vertex: i for i, vertex in enumerate(order)}
        return _digest(order[(positions[v] + steps) % n] for v in range(n))
    if task == b"lcs":
        a, b = data
        for length in range(n, 0, -1):
            for candidate in combinations(a, length):
                tail = iter(b)
                if all(x in tail for x in candidate):
                    return length
        return 0
    raise ValueError(task)
