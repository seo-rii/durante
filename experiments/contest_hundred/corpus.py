"""Register and export one hundred distinct contest-format standard-output cases."""

import argparse
import hashlib
import json
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT / "tests" / "contest"))

import additional
import named
import problems

EXTRA = "experiments/contest_hundred"
ACCURACY = "experiments/contest_accuracy"
WARM = "experiments/contest_warm"
SOURCES = {
    "bfs_grid": "tests/contest/bfs_grid/sol.erl",
    "dijkstra": "tests/contest/dijkstra/Main.java",
    "lcs": "tests/contest/lcs/sol.js",
    "fenwick": "tests/contest/fenwick/sol.py",
    "kmp": "tests/contest/kmp/sol.erl",
    "sort_bs": "tests/contest/sort_bs/sol.js",
    "deep_dfs": "tests/contest/deep_dfs/Main.java",
    "rice": f"{ACCURACY}/rice.rs",
    "money": f"{ACCURACY}/money.rs",
    "wall": f"{ACCURACY}/wall.cpp",
    "plane": f"{ACCURACY}/plane.cpp",
    "dreaming": f"{WARM}/dreaming.cpp",
    "scrivener": f"{WARM}/scrivener.cpp",
    "posterize": f"{WARM}/posterize.cpp",
    "mst": f"{EXTRA}/mst/sol.py",
    "lis": f"{EXTRA}/lis/sol.js",
    "scheduling": f"{EXTRA}/scheduling/Main.java",
    "matching": f"{EXTRA}/matching/sol.py",
    "sieve": f"{EXTRA}/sieve/sol.erl",
    "convolution": f"{EXTRA}/convolution/sol.rs",
}
LANGUAGES = {".cpp": "CPP20", ".rs": "RUST2024", ".java": "JAVA21", ".erl": "ERLANG",
             ".py": "PYPY3", ".js": "JAVASCRIPT"}
SIZES = {
    "bfs_grid": ((109, 113), (229, 241), (401, 417), (613, 619), (801, 833)),
    "dijkstra": ((1700, 9700), (5100, 26000), (11000, 55100), (17300, 96500), (25000, 145000)),
    "lcs": ((401, 617), (817, 1201), (1571, 1433), (2251, 2603), (3671, 3907)),
    "fenwick": ((1800, 2599), (4711, 9701), (13999, 19319), (29233, 39791), (61200, 88713)),
    "kmp": ((51007, 7), (250031, 13), (730001, 23), (1847071, 27), (3730093, 37)),
    "sort_bs": ((1901, 2507), (5701, 7901), (15731, 19723), (44987, 52057), (95041, 119033)),
    "deep_dfs": ((2707,), (8303,), (19037,), (41953,), (80011,)),
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def material(problem, level):
    rng = Random(f"durante-global-clock-hundred-v1/{problem}/{level + 1}")
    if problem in SIZES:
        data = getattr(problems, "gen_" + problem)(rng, *SIZES[problem][level])
        return data, problems.reference(problem, data).encode()
    generator = getattr(named, problem, None) or getattr(additional, problem)
    given, expected = generator(rng, level)
    return given.encode(), expected.encode()


def entries():
    for problem, source in SOURCES.items():
        src = (ROOT / source).read_bytes()
        suffix = Path(source).suffix
        for level in range(5):
            name = f"{problem.replace('_', '-')}-{level + 1}"
            data, answer = material(problem, level)
            row = dict(case_id=name, problem=problem, variant=level + 1, language=LANGUAGES[suffix],
                       source=f"sources/{problem}/{Path(source).name}", source_repo_path=source,
                       stdin=f"cases/{name}.in", stdout=f"cases/{name}.out",
                       source_sha256=sha(src), stdin_sha256=sha(data), stdout_sha256=sha(answer),
                       stdin_bytes=len(data), stdout_bytes=len(answer))
            yield row, src, data, answer


def generate(destination=None):
    cases = []
    for row, source, data, answer in entries():
        if destination:
            for key, value in (("source", source), ("stdin", data), ("stdout", answer)):
                path = destination / row[key]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value)
        cases.append(row)
    if len(cases) != 100 or len({r["stdin_sha256"] for r in cases}) != 100:
        raise ValueError("expected exactly 100 distinct standard inputs")
    return dict(schema=1, cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="write all verified submissions, inputs and outputs to a new directory")
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(parents=True, exist_ok=False)
    manifest = generate(args.export)
    contents = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    if args.export:
        if (HERE / "manifest.json").read_bytes() != contents.encode():
            raise ValueError("registration differs from the generated cases")
        (args.export / "manifest.json").write_text(contents)
    else:
        sys.stdout.write(contents)
