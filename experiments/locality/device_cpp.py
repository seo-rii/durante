"""Text inputs and small reference solutions for the C++ algorithm pairs.

All indices are zero-based. Ranges and LCA each have n queries, ranges use
inclusive endpoints, matches include overlaps, and even windows use the lower
median. Each program folds answers in output order into a single unsigned word.
"""

from random import Random


SIZES = {
    "ranges": (12_000, 24_000, 48_000, 96_000),
    "lca": (12_000, 24_000, 48_000, 96_000),
    "match": (220_000, 440_000, 880_000, 1_760_000),
    "median": (24_000, 48_000, 96_000, 192_000),
}

# Each pair is in compile-time METHOD order, 0 then 1.
ALGORITHMS = {
    "ranges": ("fenwick", "mo"),
    "lca": ("binary_lifting", "euler_rmq"),
    "match": ("kmp", "z"),
    "median": ("two_multisets", "compressed_fenwick"),
}


def _line(numbers):
    return " ".join(map(str, numbers)) + "\n"


def make(task: str, n: int, variant: int, seed: int) -> bytes:
    """Generate the entire input. Variant 0 is random, 1 is structured."""
    if task not in SIZES or n < 1 or variant not in (0, 1) or not 1 <= seed < 2**32:
        raise ValueError((task, n, variant, seed))
    rng = Random(seed)

    def below(limit):
        return rng.getrandbits(32) * limit >> 32

    header = f"{task} {n}"
    if task == "match":
        # Plant exact copies in noise or generate overlapping matches on runs.
        m = min(63, n // 8 + 1)
        noise = rng.getrandbits(8 * n).to_bytes(n, "little")
        if variant:
            pattern = b"A" * m
            text = noise.translate(b"A" * 255 + b"C")
            text = pattern + text[m:]
        else:
            alphabet = b"ACGT" * 64
            pattern = rng.getrandbits(8 * m).to_bytes(m, "little").translate(alphabet)
            text = bytearray(noise.translate(alphabet))
            for pos in range(below(min(n - m + 1, 4093)), n - m + 1, 4093):
                text[pos:pos + m] = pattern
        return header.encode() + b"\n" + pattern + b"\n" + text + b"\n"

    if task == "median":
        width = n // 8 + 1
        if variant:
            # A staircase with long ties and occasional wraparound.
            offset = below(257)
            values = ((offset + i // 32) % 257 for i in range(n))
        else:
            values = (below(100_000_000) for _ in range(n))
        return (f"{header} {width}\n" + _line(values)).encode()

    lines = [header + "\n"]
    if task == "lca":
        # Keep the same query stream for a recursive random tree and a path.
        lines.append(_line(i - 1 if variant else below(i) for i in range(1, n)))
        rng.seed(seed ^ 0x9E3779B9)
        for _ in range(n):
            lines.append(f"{below(n)} {below(n)}\n")
    else:
        alphabet = min(n, 16) if variant else n // 3 + 1
        lines.append(_line(below(alphabet) for _ in range(n)))
        for _ in range(n):
            left = below(n)
            if variant:
                right = min(n - 1, left + below(64))
            else:
                right = below(n)
                left, right = min(left, right), max(left, right)
            lines.append(f"{left} {right}\n")
    return "".join(lines).encode()


def controls():
    """Exercise singletons, powers of two, ties, overlaps, and deep paths."""
    for task in SIZES:
        for variant in (0, 1):
            for n, seed in ((1, 1), (2, 2**32 - 1), (7, 19), (8, 2**31),
                            (31, 5), (32, 11), (33, 17), (129, 37)):
                yield task, n, variant, seed


def _answers(raw):
    words = iter(raw.split())
    task, n = next(words), int(next(words))
    if task == b"match":
        pattern, text = next(words), next(words)
        for start in range(n - len(pattern) + 1):
            if text.startswith(pattern, start):
                yield start
    elif task == b"median":
        width = int(next(words))
        values = list(map(int, words))
        for i in range(n - width + 1):
            yield sorted(values[i:i + width])[(width - 1) // 2]
    elif task == b"ranges":
        values = [next(words) for _ in range(n)]
        for _ in range(n):
            left, right = int(next(words)), int(next(words))
            yield len(set(values[left:right + 1]))
    elif task == b"lca":
        parent = [0] + [int(next(words)) for _ in range(n - 1)]
        for _ in range(n):
            a, b = int(next(words)), int(next(words))
            ancestors = {0}
            while a:
                ancestors.add(a)
                a = parent[a]
            while b not in ancestors:
                b = parent[b]
            yield b
    else:
        raise ValueError(task)


def oracle(raw: bytes) -> int:
    """Brute force for controls only. Apply the FNV-1a step once per word."""
    result = 14695981039346656037
    for word in _answers(raw):
        result = ((result ^ word) * 1099511628211) & (2**64 - 1)
    return result
