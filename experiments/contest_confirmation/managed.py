"""Generate a fresh set of fifteen standard-output submissions per managed runtime."""

from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/contest"))
import problems


NAMESPACE = "durante-contest-confirmation-managed-v1"
SOLVERS = {
    "JAVA21": ("bfs_grid", "fenwick", "kmp"),
    "ERLANG": ("dijkstra_heap", "sort_bs", "deep_dfs"),
    "PYPY3": ("lcs", "dijkstra", "interval_cover"),
    "JAVASCRIPT": ("deep_dfs", "bfs_grid", "fenwick"),
}
FILENAMES = {"JAVA21": "Main.java", "ERLANG": "sol.erl", "PYPY3": "sol.py", "JAVASCRIPT": "sol.js"}
SIZES = {
    "bfs_grid": ((107, 137), (281, 309), (373, 457), (493, 559), (671, 689)),
    "fenwick": ((1799, 3251), (4703, 9091), (11981, 21283), (22811, 39323), (37277, 67453)),
    "kmp": ((26003, 9), (117019, 13), (377011, 21), (713039, 25), (1350083, 35)),
    "dijkstra_heap": ((8, 103), (12, 373), (17, 739), (21, 1543), (25, 2729)),
    "sort_bs": ((2081, 2927), (5813, 8893), (13759, 19379), (27103, 38011), (46349, 60013)),
    "deep_dfs": ((2731,), (8219,), (15497,), (29437,), (46237,)),
    "lcs": ((211, 263), (443, 601), (761, 953), (1193, 1307), (1777, 1999)),
    "dijkstra": ((1087, 4931), (2843, 14243), (4973, 24247), (8027, 40933), (12743, 64709)),
    "interval_cover": ((109, 401), (269, 1171), (683, 3037), (1877, 8317), (4051, 20233)),
}


def cover_answer(target, intervals):
    """Shortest paths between reachable right endpoints; each chosen interval costs one."""
    incoming = [[] for _ in range(target + 1)]
    for left, right in intervals:
        incoming[right].append(left)
    unreachable = len(intervals) + 1
    distances = [0] + [unreachable] * target
    for right in range(1, target + 1):
        if incoming[right]:
            # The earliest left endpoint admits every predecessor admitted by any interval ending here.
            start = min(incoming[right])
            distances[right] = min(unreachable, 1 + min(distances[start:right]))
    return -1 if distances[target] == unreachable else distances[target]


def cover_input(rng, target, count, variant):
    intervals = []
    end = 0
    while end < target:
        right = min(target, end + rng.randint(2, 17))
        intervals.append((end, right))
        end = right
    for _ in range(count - len(intervals)):
        left = rng.randrange(target)
        intervals.append((left, min(target, left + rng.randint(1, 43))))
    if variant == 3:
        cut = target // 2
        intervals = [(left, right) for left, right in intervals if not left <= cut < right]
    rng.shuffle(intervals)
    text = f"{target} {len(intervals)}\n" + "".join(f"{left} {right}\n" for left, right in intervals)
    return text.encode(), f"{cover_answer(target, intervals)}\n".encode()


def cases(*, namespace=NAMESPACE, sizes=None):
    for language, names in SOLVERS.items():
        for problem in names:
            implementation = "dijkstra" if problem == "dijkstra_heap" else problem
            source = ("experiments/contest_confirmation/interval_cover.py" if problem == "interval_cover"
                      else f"tests/contest/{implementation}/{FILENAMES[language]}")
            seed_source = source
            if language == "JAVASCRIPT" and problem == "deep_dfs":
                # Preserve the registered inputs while using an iterative submission for deep trees.
                source = "experiments/contest_confirmation/deep_dfs.js"
            problem_sizes = SIZES[problem] if sizes is None else sizes[language, problem]
            for variant, size in enumerate(problem_sizes, 1):
                name = f"managed-{language.lower()}-{problem.replace('_', '-')}-{variant}"
                rng = Random(f"{namespace}/{seed_source}/{problem}/{variant}")
                if problem == "interval_cover":
                    data, expected = cover_input(rng, *size, variant)
                else:
                    data = getattr(problems, "gen_" + problem)(rng, *size)
                    expected = problems.reference(problem, data).encode()
                yield name, problem, variant, language, source, data, expected
