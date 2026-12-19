"""Compare two independently implemented algorithms on each of 24 new inputs.

One static C++ and one Rust binary take the same problem name, size and
xorshift32 seed. Both generate their own data. The ordinary meter sees
neither a problem-dependent option nor a native reading.
"""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from . import contest, crossover_replay as crossover, default_model as model
from . import long_worker as worker, pair_oracle, revision, worker_inputs
from collect import require


ARCHIVE = model.HERE / "solver-pairs-replay.json.gz"
CAPTURES = (
    ("CPU 1 first", ARCHIVE, 1, "c73868bfeb8fef32ac63d8cfb4b2c1ef4a58de2bc42d6c43f168aa0bf06d9804"),
    ("CPU 3", model.HERE / "solver-pairs-cpu3.json.gz", 3,
     "9f96f13d4f06a4fe0a86b4e58a414f4461cd74594cebcdd331cb7b5920100fc8"),
    ("CPU 1 repeat", model.HERE / "solver-pairs-repeat.json.gz", 1,
     "092623b6c582ea8d8eadb1928135f13b7bfb2e73167e4d76a9f0852b95371f1e"),
)
SIZES = {
    "merge": (50_000, 150_001, 400_000, 950_001),
    "mst": (25_000, 60_000, 125_000, 230_000),
    "kmer": (750_000, 1_600_000, 3_000_000, 5_000_000),
    "subsets": (18, 19, 20, 21),
    "lis": (80_000, 250_000, 700_000, 1_700_000),
    "inverse": (150_000, 400_000, 850_000, 1_800_000),
}
SEEDS = (1, 0x9e3779b9, 0x12345678, 0xdeadbeef)
COMMANDS = {
    "CPP20": ("g++", "-std=gnu++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror", "-pedantic", "solver_pairs.cpp"),
    "RUST2024": ("rustc", "--edition", "2024", "-O", "-Dwarnings", "solver_pairs.rs"),
}
COUNT = 2 * len(SIZES) * len(SEEDS)
ANSWERS = {
    "merge": [244160408247, 804844980330, 2324989234831, 5882898997639],
    "mst": [4807770318, 11451571162, 23989076683, 44013825764],
    "kmer": [2906, 6224, 11555, 19241],
    "subsets": [215218894195808, 1074237310779151, 5363281972248299, 26779366308836086],
    "lis": [556, 982, 1648, 2564],
    "inverse": [720401676, 672728143, 498003440, 727408461],
}
SOURCES = {
    "CPP20": "3cf923b69ec62481ac42feddd6f26042bcccc6262e35e9c7ed50f95837e71b56",
    "RUST2024": "fdc5ba9b3bbf7ed612af8f95902bac5fd4e045b974a7fe1b9e8188a9c73e64d6",
}
BINARIES = {
    "CPP20": "c0db6ac28c117eb20a394a58b53e4e6dea0463b57f912f457caaf25bb6194507",
    "RUST2024": "7ea49feebf6f4b6a908a690cb559c4b84357c1162c2596963278904bf173fca2",
}
ORDINARY = "7535182e9a2ca07f046e436c1c69facec8b5a41d3d145f40fad9b41f04727c1c"
NATIVE = "ec32948bad965c7e95fc81f29730fd6b5ba904c33b2a5ec52635993077e41281"


def stdin(task, n, seed):
    return f"{task} {n} {seed}\n".encode()


def build(commands=COMMANDS, seeds=None):
    """Check small inputs independently, then cross-check every full answer."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        binaries = {}
        for lang, cmd in commands.items():
            (root / cmd[-1]).write_bytes((model.HERE / cmd[-1]).read_bytes())
            subprocess.run([*cmd, "-o", lang], cwd=root, check=True)
            binaries[lang] = (root / lang).read_bytes()

        def solve(task, n, seed):
            outputs = []
            for lang in commands:
                run = subprocess.run([root / lang], input=stdin(task, n, seed),
                                     check=True, capture_output=True, timeout=20)
                value = int(run.stdout)
                require(0 <= value < 2**64 and run.stdout == f"{value}\n".encode() and not run.stderr,
                        f"invalid {lang} answer for {task} {n} {seed}")
                outputs.append(value)
            require(len(set(outputs)) == 1, f"different solver outputs for {task} {n} {seed}")
            return outputs[0]

        for case in pair_oracle.controls():
            require(solve(*case) == pair_oracle.answer(*case), f"incorrect small answer for {case}")
        answers = {task: [solve(task, n, seeds[task] if seeds else seed)
                          for n, seed in zip(sizes, SEEDS, strict=True)]
                   for task, sizes in SIZES.items()}
        return binaries, answers


def cases():
    # Alternate which binary runs first, both within each task and within
    # each round. Keep the underlying workload fixed across the pair.
    for level, seed in enumerate(SEEDS):
        for index, (task, sizes) in enumerate(SIZES.items()):
            languages = tuple(COMMANDS)
            for lang in (languages[::-1] if (index + level) % 2 else languages):
                yield task, level, sizes[level], seed, lang


def registration():
    for lang, cmd in COMMANDS.items():
        require(worker.digest((model.HERE / cmd[-1]).read_bytes()) == SOURCES[lang], "different solver source")
    for task, level, n, seed, lang in cases():
        text = stdin(task, n, seed)
        output = f"{ANSWERS[task][level]}\n".encode()
        spec = dict(case=f"{task}/{n}/{lang}", problem=task, level=level, language=lang,
                    binary_sha256=BINARIES[lang], input_sha256=worker.digest(text), expected_sha256=worker.digest(output))
        yield spec, text, output


def prepare(path):
    registered = list(registration())
    binaries, answers = build()
    require(answers == ANSWERS, "different full solver answers")
    require({k: worker.digest(v) for k, v in binaries.items()} == BINARIES, "different solver binaries")
    packets = ((spec, binaries[spec["language"]], text, output) for spec, text, output in registered)
    require(worker_inputs.write_requests(path, packets) == ORDINARY, "different solver requests")


def relative(pairs):
    """Compare second / first. A stable order needs disjoint native ranges."""
    details = []
    for first, second in pairs:
        a, b = first["references"], second["references"]
        x, y = first["estimates"][0], second["estimates"][0]
        m, n = model.native.twice_median(a), model.native.twice_median(b)
        # Compare ratios before rounding. Use the same factor tolerance
        # whichever solver is the numerator.
        low, high = sorted((y * m, x * n))
        stable = max(a) < min(b) or max(b) < min(a)
        details.append(dict(first=first["case"], second=second["case"], stable=stable,
                            first_range_ns=[min(a), max(a)], second_range_ns=[min(b), max(b)],
                            correct_order=(n - m) * (y - x) > 0, native=n / m, predicted=y / x,
                            factor=high / low, within_factor_1_3=10 * high <= 13 * low))
    return dict(n=len(details), stable=sum(d["stable"] for d in details),
                correct_stable=sum(d["stable"] and d["correct_order"] for d in details),
                within_factor_1_3=sum(d["within_factor_1_3"] for d in details),
                median_factor=median(d["factor"] for d in details), details=details)


def scale_bounds(rows):
    # These are separate, optimistic in-sample limits. Do not apply either
    # multiplier to the estimates or learn prices from the measured CPU.
    limits = [(r["estimates"][0], c["limit_ms"], contest.TLE in c["native"])
              for r in rows for c in r["cells"] if len(c["native"]) == 1]
    native = [model.native.twice_median(r["references"]) for r in rows]
    estimates = [2 * r["estimates"][0] for r in rows]
    return dict(max_within_30pct=worker.scale_coverage(native, estimates, 30), **contest.scale_bounds(limits))


def checked_schedule(data):
    specs = [s for s, _, _ in registration()]
    require(model.fingerprint(specs) == "b4b28c5579a238d7e0d19f881366c43c373a2ff2b3885d7666c6530c04b68e42",
            "different solver registration")
    rows, result = crossover.checked_rows(data, specs, offset=0, count=COUNT, ordinary=ORDINARY, native=NATIVE)
    groups = {(s["problem"], s["level"], s["language"]): row for s, row in zip(specs, rows, strict=True)}
    levels = range(len(SEEDS))
    algorithms = relative((groups[task, i, "CPP20"], groups[task, i, "RUST2024"])
                          for task in SIZES for i in levels)
    growth = relative((groups[task, i - 1, lang], groups[task, i, lang])
                      for task in SIZES for lang in COMMANDS for i in levels if i)
    result.update(scale_bounds=scale_bounds(rows), algorithms=algorithms, growth=growth)
    result["by_task"] = {task: crossover.compare([groups[task, i, lang] for i in levels for lang in COMMANDS])
                         for task in SIZES}
    result["by_language"] = {lang: crossover.compare([groups[t, i, lang] for t in SIZES for i in levels])
                             for lang in COMMANDS}
    return rows, result


def score(data):
    return checked_schedule(data)[1]


def common_order(runs, *, keys=("algorithms", "growth")):
    """Require disjoint timing ranges even after pooling all native repeats."""
    result = {}
    for key in keys:
        stable = correct = within = n = 0
        for series in zip(*(run[key]["details"] for run in runs), strict=True):
            require(len({(p["first"], p["second"]) for p in series}) == 1, "different solver contrasts")
            n += 1
            within += all(p["within_factor_1_3"] for p in series)
            # Use each acquisition's own first estimate. For the reference
            # order the slower program must be slower than the entire range
            # of the other across cores and schedules.
            left = max(p["first_range_ns"][1] for p in series) < min(p["second_range_ns"][0] for p in series)
            right = max(p["second_range_ns"][1] for p in series) < min(p["first_range_ns"][0] for p in series)
            if left or right:
                stable += 1
                correct += all(p["correct_order"] for p in series)
        result[key] = dict(n=n, stable=stable, correct_stable=correct, within_factor_1_3=within)
    return result


def repeatability(schedules):
    """Keep each schedule's votes and integer deadlines. Never pool the votes."""
    native_changes, estimate_changes = [], []
    flips = unanimous = local_errors = 0
    other = {}
    for runs in zip(*schedules.values(), strict=True):
        require(len({row["case"] for row in runs}) == 1, "different repeated input")
        predictions = [ns for row in runs for ns in row["estimates"]]
        medians = [model.native.twice_median(row["references"]) for row in runs]
        for values, changes in ((predictions, estimate_changes), (medians, native_changes)):
            changes.append(100 * (max(values) - min(values)) / median(values))
        for name, row, local in zip(schedules, runs, medians, strict=True):
            for cell in row["cells"]:
                if len(cell["native"]) != 1:
                    continue
                unanimous += 1
                limit = cell["limit_ms"] * 1_000_000
                timeout = contest.TLE in cell["native"]
                flips += min(predictions) <= limit < max(predictions)
                local_errors += (local > 2 * limit) != timeout
                # A fresh reference from the same executable on another
                # acquisition. The inputs match but CPU speeds may not.
                for source, ns in zip(schedules, medians, strict=True):
                    if source != name:
                        other.setdefault((name, source), []).append((timeout, ns > 2 * limit))

    def spread(changes):
        return dict(median_pct=median(changes), max_pct=max(changes))

    return dict(inputs=len(native_changes), unanimous=unanimous, flips=flips,
                native_medians=spread(native_changes), estimates=spread(estimate_changes),
                own_median_errors=local_errors,
                other_medians=[dict(target=name, source=source, **model.verdict_errors(votes))
                               for (name, source), votes in other.items()])


def read_capture(path, requests=None):
    pins = {file: sha for _, file, _, sha in CAPTURES}
    return crossover.read_capture(path, pins, requests, offset=0, count=COUNT, expected=ORDINARY)


def score_captures(captures, read, check, requests, keys):
    schedules, runs = {}, {}
    seen = set()
    for name, path, cpu, _ in captures:
        require(name not in schedules, "duplicate solver schedule")
        data = read(path, requests)
        require(data["meta"]["cpu"] == cpu, "different solver CPU")
        schedules[name], runs[name] = check(data)
        # Repeated requests are intentional. Each native vote and each
        # measured run must still come from a fresh HTTP response.
        responses = {trial["receipt"]["sse_sha256"] for row in data["rows"] for trial in row["trials"]}
        require(seen.isdisjoint(responses), "reused response across solver schedules")
        seen.update(responses)
    common = common_order(list(runs.values()), keys=keys)
    return dict(runs=runs, common_order=common, repeatability=repeatability(schedules))


def registered_scores(requests=None):
    return score_captures(CAPTURES, read_capture, checked_schedule, requests, ("algorithms", "growth"))


def cli(description, *, count, ordinary, prepare, read_capture, score, registered_scores):
    parser = argparse.ArgumentParser(description=description)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--prepare", type=Path)
    op.add_argument("--check", type=Path)
    op.add_argument("--pack", type=Path)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.prepare or args.check:
        if args.prepare:
            prepare(args.prepare)
        print(worker_inputs.check_requests(args.prepare or args.check, count=count, expected=ordinary))
        return
    if not args.pack and not args.archive:
        print(json.dumps(registered_scores(args.requests), indent=2, allow_nan=False))
        return
    if args.pack:
        if not args.requests or not args.archive or args.archive.exists():
            parser.error("supply --requests and a new archive path")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
        crossover.verify_packets(data, args.requests, offset=0, count=count, expected=ordinary)
    else:
        data = read_capture(args.archive, args.requests)
    result = score(data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    cli(__doc__, count=COUNT, ordinary=ORDINARY, prepare=prepare, read_capture=read_capture,
        score=score, registered_scores=registered_scores)
