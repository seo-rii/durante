"""Generate independent runtime coverage and native sensitivity suites."""

import argparse
from pathlib import Path
from random import Random
import sys
import tempfile

import managed
from native import native
from register import verified


HERE = Path(__file__).resolve().parent
NAMESPACE = "durante-contest-confirmation-followup-v1"
MATRIX_SOLVERS = {
    "CPP20": ("bfs_grid", "fenwick", "sort_bs"),
    "RUST2024": ("deep_dfs", "kmp", "dijkstra"),
    "JAVA21": ("lcs", "sort_bs", "dijkstra"),
    "ERLANG": ("bfs_grid", "fenwick", "kmp"),
    "PYPY3": ("deep_dfs", "fenwick", "sort_bs"),
    "JAVASCRIPT": ("kmp", "sort_bs", "dijkstra"),
}
SOLVER_FILES = {"CPP20": "sol.cpp", "RUST2024": "sol.rs", **managed.FILENAMES}
# Each problem spans five size bands, from small startup-dominated inputs
# to enough work to exercise input parsing, traversal or allocation.
MATRIX_SIZES = {
    "bfs_grid": ((13, 19), (73, 103), (199, 229), (347, 431), (569, 607)),
    "deep_dfs": ((31,), (251,), (1657,), (7187,), (19079,)),
    "dijkstra": ((41, 177), (257, 1531), (1031, 6037), (4027, 15031), (8171, 39019)),
    "fenwick": ((37, 109), (349, 977), (3109, 6977), (12011, 21939), (36187, 54027)),
    "kmp": ((131, 7), (2663, 11), (57041, 17), (260003, 29), (1031009, 31)),
    "lcs": ((19, 43), (139, 251), (379, 673), (887, 1181), (1601, 2153)),
    "sort_bs": ((43, 113), (467, 1999), (3229, 7967), (11287, 21911), (34039, 50531)),
}
COIN_TARGETS = (98321, 393241, 786433, 1179679, 1769473, 2621459)
COIN_COUNTS = (31, 79, 157, 233)
GRID_DIMENSIONS = ((509, 769), (1087, 1531), (1613, 2063), (2203, 3079),
                   (3109, 3863), (4127, 4547))
GRID_LAYOUTS = ("open", "perforated", "partitioned", "corridor")


def matrix_cases():
    for language, problems in MATRIX_SOLVERS.items():
        for problem in problems:
            source = f"tests/contest/{problem}/{SOLVER_FILES[language]}"
            for variant, size in enumerate(MATRIX_SIZES[problem], 1):
                name = f"runtime-matrix-{language.lower()}-{problem.replace('_', '-')}-{variant}"
                rng = Random(f"{NAMESPACE}/{name}")
                data = getattr(managed.problems, f"gen_{problem}")(rng, *size)
                answer = managed.problems.reference(problem, data).encode()
                yield name, problem, variant, language, source, data, answer


def grid_case(rng, height, width, layout):
    size = height * width
    distance = height + width - 2
    header = f"{height} {width}\n".encode()
    full = b"." * width + b"\n"
    blocked = b"#" * width + b"\n"
    if layout == "open":
        row = rng.randrange(1, height - 1)
        col = rng.randrange(1, width - 1)
        with_obstacle = full[:col] + b"#" + full[col + 1:]
        rows = full * row + with_obstacle + full * (height - row - 1)
        return header + rows, f"{distance} {size - 1}\n".encode()
    if layout == "perforated":
        return native.grid(rng, height, width)
    if layout == "partitioned":
        barrier = rng.randrange(height // 3, 2 * height // 3)
        rows = full * barrier + blocked + full * (height - barrier - 1)
        return header + rows, f"-1 {barrier * width}\n".encode()
    if layout == "corridor":
        corridor = b"#" * (width - 1) + b".\n"
        return header + full + corridor * (height - 1), f"{distance} {distance + 1}\n".encode()
    raise ValueError(f"unknown grid layout {layout!r}")


def sensitivity_cases():
    for scale, target in enumerate(COIN_TARGETS, 1):
        for band, count in enumerate(COIN_COUNTS, 1):
            name = f"native-sensitivity-coins-{scale}-denominations-{count}"
            data, answer = native.coins(Random(f"{NAMESPACE}/{name}"), target, count)
            variant = (scale - 1) * len(COIN_COUNTS) + band
            yield name, "coins", variant, "CPP20", native.SOURCES["coins"], data, answer
    for scale, (height, width) in enumerate(GRID_DIMENSIONS, 1):
        for band, layout in enumerate(GRID_LAYOUTS, 1):
            name = f"native-sensitivity-grid-{scale}-{layout}"
            data, answer = grid_case(Random(f"{NAMESPACE}/{name}"), height, width, layout)
            variant = (scale - 1) * len(GRID_LAYOUTS) + band
            yield name, "grid", variant, "RUST2024", native.SOURCES["grid"], data, answer


SUITES = {"runtime-matrix": matrix_cases, "native-sensitivity": sensitivity_cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("--export", type=Path, help="write inputs, oracles and manifest to a new directory")
    parser.add_argument("--verify", action="store_true", help="build solvers and check exact stdout locally")
    args = parser.parse_args()
    rows = SUITES[args.suite]()
    if args.export:
        args.export.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        if args.verify:
            rows = verified(rows, Path(tmp))
        manifest = native.export_cases(args.export, rows)
    if (args.verify or args.export) and manifest != (HERE / f"{args.suite}-manifest.json").read_bytes():
        raise ValueError("generated inputs, oracles or sources differ from the registered suite")
    if args.export:
        (args.export / "manifest.json").write_bytes(manifest)
    else:
        sys.stdout.buffer.write(manifest)


if __name__ == "__main__":
    main()
