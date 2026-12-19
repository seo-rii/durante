"""Apply a common per-input deadline to one executable over all worker-eligible inputs."""
from collections import defaultdict

from . import device_votes as votes, trial_ranking
from collect import require

CPUS = ("cpu0", "cpu2")
ARMS = ("installed", "plus")


def readings(arms):
    return (*CPUS, *(f"{arm}_{cpu}" for arm in arms for cpu in CPUS))


READINGS = readings(ARMS)


def reference(cases):
    """A certain failure on any input decides the submission even if other votes split."""
    held = [set(v for cpu in CPUS for v in case[cpu][1:]) for case in cases]
    if {votes.TLE} in held:
        return votes.TLE
    if all(status == {votes.AC} for status in held):
        return votes.AC
    return None


def compare(specs, cells, panels, deadlines, observed, *, arms=ARMS):
    """Keep the two CPUs and the first launch on each. Never combine their fastest readings."""
    sources = readings(arms)
    grid = trial_ranking.build_grid(specs)
    by_problem = defaultdict(lambda: defaultdict(list))
    positions = {(s["problem"], s["label"]): i for i, s in enumerate(specs)}
    require(len(cells) == len(specs) * len(deadlines), "incomplete submission votes")
    for (name, _), entries in grid.items():
        for build, key in entries.items():
            by_problem[name][build].append(positions[key])
    rows = []
    for name, builds in sorted(by_problem.items()):
        peak = {}
        for build, indices in builds.items():
            peak[build] = {}
            keys = [(name, specs[j]["label"]) for j in indices]
            if all(k in observed for k in keys):
                for i, cpu in enumerate(CPUS):
                    peak[build][cpu] = max(observed[k][i]["worker"] for k in keys)
            for arm in arms:
                times = panels[name]["arms"][arm]["timings"]
                for i, cpu in enumerate(CPUS):
                    peak[build][arm + "_" + cpu] = max(
                        times[specs[j]["label"]][i]["estimates"][0] for j in indices)
        for ms in deadlines:
            actual = {}
            passed = {k: [] for k in sources}
            for build, indices in sorted(builds.items()):
                cases = [cells[j, ms] for j in indices]
                actual[build] = reference(cases)
                for cpu in CPUS:
                    if all(case[cpu][0] == votes.AC for case in cases):
                        passed[cpu].append(build)
                for key, ns in peak[build].items():
                    if key not in CPUS and ns <= ms * 1_000_000:
                        passed[key].append(build)
            # To separate *all* four builds, the slowest passing peak
            # must be strictly below the fastest failing peak. Preserve
            # the real first-vote decisions separately from this test.
            bounds = {}
            if set(actual.values()) == {votes.AC, votes.TLE}:
                for key in sources:
                    if all(key in times for times in peak.values()):
                        slowest = max(peak[b][key] for b, status in actual.items() if status == votes.AC)
                        fastest = min(peak[b][key] for b, status in actual.items() if status == votes.TLE)
                        bounds[key] = [slowest, fastest]
            rows.append(dict(problem=name, ms=ms, inputs=len(next(iter(builds.values()))),
                             actual=actual, passed=passed, bounds=bounds))
    return rows


def outcomes(rows, *, arms=ARMS):
    """Count individual executable decisions and exact four-build passing sets."""
    require(rows and len({(r["problem"], r["ms"]) for r in rows}) == len(rows),
            "missing or duplicate submission grid")
    stable = [r for r in rows if None not in r["actual"].values()]
    separated = [r for r in stable if len(set(r["actual"].values())) > 1]

    def matched(r, key):
        return all((build in r["passed"][key]) == (status == votes.AC)
                   for build, status in r["actual"].items())

    summary = {}
    for key in readings(arms):
        checks = [(status, votes.AC if build in r["passed"][key] else votes.TLE)
                  for r in rows for build, status in r["actual"].items() if status is not None]
        endpoints = [dict(limit_ms=r["ms"], peaks=r["bounds"][key])
                     for r in separated if key in r["bounds"]]
        limits = votes.scale_ceiling(endpoints, "peaks")
        summary[key] = dict(**votes.tally(checks), peak_bounds=dict(n=len(endpoints), **limits),
                            all_four=sum(matched(r, key) for r in stable),
                            separated=sum(matched(r, key) for r in separated))
    return dict(problems=len({r["problem"] for r in rows}), grids=len(rows), stable=len(stable),
                separated=len(separated), readings=summary)


def summarize(result):
    rows = [row for batch in result["batches"].values() for row in batch["submissions"]]
    summary = outcomes(rows)
    coverage = {}
    for batch in result["batches"].values():
        for name, registered in batch["registered_inputs"].items():
            require(name not in coverage, "duplicate submission problem")
            coverage[name] = dict(registered=registered, eligible=0)
    for row in rows:
        counts = coverage.get(row["problem"])
        require(counts and counts["eligible"] in (0, row["inputs"])
                and 0 < row["inputs"] <= counts["registered"], "inconsistent submission coverage")
        counts["eligible"] = row["inputs"]
    return dict(authority=result["authority"], installed=result["installed"], candidate=result["candidate"],
                **summary, input_coverage=coverage, rows=rows)
