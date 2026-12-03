"""Deterministic long-running native algorithm inputs and independent output oracles."""

import argparse
import hashlib
import io
import json
from pathlib import Path
from random import Random


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = {
    "lcs": "tests/contest/lcs/sol.rs",
    "convolution": "experiments/contest_hundred/convolution/sol.rs",
    "grid": "tests/contest/bfs_grid/sol.rs",
    "coins": "experiments/capacity_misses/coin_scale/coin.cpp",
    "paths": "experiments/judge_disagreement/variants/dijkstra/bellman_ford_edges.cpp",
    "wall": "experiments/contest_accuracy/wall.cpp",
}
SIZES = {
    "lcs": ((18000, 20200), (25200, 27700)),
    "convolution": ((36000, 41000), (54600, 57000)),
    "grid": ((3997, 4507), (4631, 5300)),
    "coins": ((2000000, 191), (2950000, 285)),
    "paths": ((12000, 4), (14900, 5)),
    "wall": ((640000, 410000), (880000, 500000)),
}


def lcs(rng, n, m):
    alphabet = b"abcdeghjkl"
    a = bytes(rng.choices(alphabet, k=n))
    b = bytes(rng.choices(alphabet, k=m))
    # The set bits of this bit-parallel LCS row encode adjacent prefix-length changes.
    masks = {}
    for c in alphabet:
        packed = bytearray((m + 7) // 8)
        for j, v in enumerate(b):
            if v == c:
                packed[j // 8] |= 1 << (j % 8)
        masks[c] = int.from_bytes(packed, "little")
    row = 0
    for c in a:
        x = row | masks[c]
        row = x & ~(x - ((row << 1) | 1))
    return a + b"\n" + b + b"\n", f"{row.bit_count()}\n".encode()


def convolution(rng, n, m):
    a, b = (rng.randbytes(length).translate(bytes(i % 8 for i in range(256))) for length in (n, m))
    # Kronecker substitution gives the exact convolution: each coefficient fits in 32 bits.
    assert min(n, m) * 7**2 < 2**32
    def packed(values):
        buf = bytearray(4 * len(values))
        buf[::4] = values
        return int.from_bytes(buf, "little")
    product = (packed(a) * packed(b)).to_bytes(4 * (n + m - 1), "little")
    answer = " ".join(str(int.from_bytes(product[i:i + 4], "little")) for i in range(0, len(product), 4))
    data = f"{n} {m}\n" + " ".join(map(str, a)) + "\n" + " ".join(map(str, b)) + "\n"
    return data.encode(), (answer + "\n").encode()


def grid(rng, h, w):
    output = io.BytesIO()
    output.write(f"{h} {w}\n".encode())
    blocked = 0
    table = bytes(ord("#") if i % 3 else ord(".") for i in range(256))
    for r in range(h):
        line = bytearray(b"." * w)
        if 0 < r < h - 1 and r % 2:
            interior = rng.randbytes(len(range(1, w - 1, 2))).translate(table)
            line[1:w - 1:2] = interior
            blocked += interior.count(b"#")
        output.write(line + b"\n")
    # The perimeter gives a shortest monotone route and the even rows and columns connect all open cells.
    return output.getvalue(), f"{h + w - 2} {h * w - blocked}\n".encode()


def coins(rng, target, count):
    # Include denominations that realize the lower bound ceil(target / largest)
    # exactly while the remaining sampled denominations exercise the full DP.
    largest = 4109
    rest = target % largest
    small = sorted(set(range(1, largest)) - {rest})
    coins = [largest, rest] + rng.sample(small, count - 2)
    assert rest > 0
    rng.shuffle(coins)
    text = f"{target} {count}\n" + " ".join(map(str, coins)) + "\n"
    return text.encode(), f"{(target + largest - 1) // largest}\n".encode()


def paths(rng, n, fanout):
    # The weighted forward chain realizes every shortest distance. Back edges are
    # positive; decreasing source order reveals one new vertex per Bellman-Ford pass.
    weight = [rng.randrange(1, 700) for _ in range(n - 1)]
    edges = io.StringIO()
    count = 0
    for u in range(n, 0, -1):
        if u < n:
            edges.write(f"{u} {u+1} {weight[u-1]}\n")
            count += 1
        if u > 1:
            for _ in range(fanout):
                edges.write(f"{u} {rng.randrange(1, u)} {rng.randrange(1, 901)}\n")
                count += 1
    total = sum(w * (n - 1 - i) for i, w in enumerate(weight))
    data = f"{n} {count}\n" + edges.getvalue()
    return data.encode(), f"{sum(weight)} {n} {total}\n".encode()


def wall(rng, n, count):
    # For each of the seven height thresholds, the last raise/lower that crosses
    # that threshold determines each cell. A successor list skips decided cells.
    data = io.StringIO()
    data.write(f"{n} {count}\n")
    ops = []
    for _ in range(count):
        a, b = sorted((rng.randrange(n), rng.randrange(n)))
        op, h = rng.randrange(1, 3), rng.randrange(8)
        ops.append((op, a, b, h))
        data.write(f"{op} {a} {b} {h}\n")
    heights = bytearray(n)
    for threshold in range(1, 8):
        successor = list(range(n + 1))
        def next_cell(i):
            while successor[i] != i:
                successor[i] = successor[successor[i]]
                i = successor[i]
            return i
        for op, a, b, h in reversed(ops):
            if (op == 1) != (h >= threshold):
                continue
            i = next_cell(a)
            while i <= b:
                if op == 1:
                    heights[i] += 1
                successor[i] = i + 1
                i = next_cell(i + 1)
    result = bytearray(b"0\n" * n)
    result[::2] = heights.translate(bytes((i + 48) % 256 for i in range(256)))
    return data.getvalue().encode(), bytes(result)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def material(problem, variant):
    case_id = f"{problem}-{variant}"
    rng = Random("durante-long-native-algorithms-v1/" + case_id)
    return globals()[problem](rng, *SIZES[problem][variant - 1])


def export_cases(destination, cases):
    rows = []
    for name, problem, variant, language, path, data, answer in cases:
        row = dict(case_id=name, problem=problem, variant=variant, language=language,
                   source=path, source_sha256=digest((ROOT / path).read_bytes()), stdin_sha256=digest(data),
                   stdout_sha256=digest(answer), stdin_bytes=len(data), stdout_bytes=len(answer))
        if destination is not None:
            (destination / (name + ".in")).write_bytes(data)
            (destination / (name + ".out")).write_bytes(answer)
        rows.append(row)
    if (len(rows) != len({r["case_id"] for r in rows})
            or len(rows) != len({r["stdin_sha256"] for r in rows})):
        raise ValueError("duplicate case ID or input bytes")
    return (json.dumps(dict(schema=1, cases=rows), sort_keys=True, indent=2) + "\n").encode()


def pilot_cases():
    for problem, path in SOURCES.items():
        language = "CPP20" if path.endswith(".cpp") else "RUST2024"
        for variant in (1, 2):
            yield (f"{problem}-{variant}", problem, variant, language, path, *material(problem, variant))


def export(destination):
    return export_cases(destination, pilot_cases())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(exist_ok=False)
        manifest = export(args.export)
        if manifest != (HERE / "manifest.json").read_bytes():
            raise ValueError("input or oracle differs from the registration")
        (args.export / "manifest.json").write_bytes(manifest)
    else:
        print(export(None).decode(), end="")
