"""Replay paired diagnostic clients against the direct CPU controls and fixed worker votes."""
from collections import Counter, defaultdict
import json
import re

from . import benchmark, default_model as model, device, device_controls as controls, device_metrics as metrics
from . import device_native as native, device_study, device_votes as votes, revision, walk_measure
from collect import require, uint

ARCHIVE = model.HERE / "device-combined.json.gz"
ARCHIVE_SHA256 = "2b1acf081a25b889e81bca2573d1f88250f30bd7d71b86658c0da7e82df50596"
PIN = "229ab366d3e6858d6fb2602bf1a9d3d68bb1d6fc05cfc898c7a6b1154f57ec5b"
ARMS = ("control", "altered")
PANELS = device_study.PANELS
MEASURED = {"instructions", "movs_bytes", "stos_bytes", "movs_entries", "stos_entries", "activity",
            "locality", "rep_locality", "cpu_ns", "wall_ns", "estimate_ns"}


def schedule(n):
    """Reverse the input order and swap which client runs first in the second pass."""
    for repeat, direction in enumerate(metrics.DIRECTIONS):
        for i in range(n)[::-1 if repeat else 1]:
            for arm in ARMS[::-1 if (i + repeat) % 2 else 1]:
                yield repeat, direction, i, arm


def validate(data, expected_altered_sha, *, expected_cpu=1):
    frozen = model.read_model()
    require(isinstance(expected_altered_sha, str) and re.fullmatch("[0-9a-f]{64}", expected_altered_sha)
            and expected_altered_sha != walk_measure.CONTROL, "expected a distinct diagnostic client")
    binaries = dict(control=walk_measure.CONTROL, altered=expected_altered_sha, drrun=frozen["engine"]["drrun"])
    header = dict(cpu=uint(expected_cpu, "CPU"), host="AMD EPYC 7B12", model=model.FROZEN_SHA256,
                  registrations={k: p.registration for k, p in PANELS.items()}, binaries=binaries, clock=True,
                  client=benchmark.CLIENT, aslr_disabled=False, launch="direct_exec_wait4", rounds=2)
    require(isinstance(data, dict) and set(data) == {"header", "rows"} and model.exact_object(data["header"], header),
            "unexpected paired measurement protocol")
    specs = [(name, s) for name, panel in PANELS.items() for s in device.registered(panel)]
    require(len(specs) == 480 and isinstance(data["rows"], list) and len(data["rows"]) == 4 * len(specs),
            "incomplete paired measurements")
    records = {}
    for (rep, direction, i, arm), row in zip(schedule(len(specs)), data["rows"], strict=True):
        name, spec = specs[i]
        identity = dict(arm="v15", index=i, case=spec["case"], panel=name, variant=arm, repeat=rep,
                        binary_sha256=spec["binary_sha256"], input_sha256=spec["input_sha256"],
                        stdout_sha256=spec["expected_sha256"])
        require(isinstance(row, dict) and set(row) == identity.keys() | MEASURED
                and model.exact_object({k: row[k] for k in identity}, identity),
                "wrong client order, executable, input or answer")
        prediction = model.estimate_ns(model.features(row), frozen)
        require(row["activity"]["version"] == 2 and row["cpu_ns"] % 1000 == 0
                and uint(row["estimate_ns"], "estimate") == prediction > 0, "invalid timing or estimate")
        records[name, spec["case"], arm, direction] = row
    require(len(records) == len(data["rows"]), "duplicate paired case")
    return records


def direct():
    """Read each direct acquisition once. GCC and Clang shared a single schedule."""
    groups = [(native.STANDARD, controls.CPU0, controls.CPU2), (native.BUILDS, controls.BUILD0, controls.BUILD2),
              (native.WINDOW, controls.WINDOW0, controls.WINDOW2), (native.MEMORY, controls.MEMORY0, controls.MEMORY2)]
    result = defaultdict(dict)
    for panels, first, second in groups:
        for d, cpu, path in zip(metrics.DIRECTIONS, native.CPUS, (first, second), strict=True):
            data = revision.read(path)
            require(model.fingerprint(data) == controls.PINS[path] and data["meta"]["cpu"] == cpu,
                    "different direct CPU control")
            rows = native.validate(data, panels=panels)
            offset = 0
            for panel in panels:
                result[panel.name][d] = rows[offset:offset + panel.count]
                offset += panel.count
            require(offset == len(rows), "unexpected direct control size")
    return result


def deadline_cells(panel):
    """Preserve the first vote per CPU for comparison at the same deadlines."""
    cells = defaultdict(lambda: defaultdict(list))
    seen = set()
    for cpu in (2, 0):
        data = votes.limits.read(panel, cpu)
        votes.limits.validate(data, panel)
        for group in data["rows"]:
            for trial in group["trials"]:
                receipt = trial["receipt"]
                sha = receipt["sse_sha256"]
                require(sha not in seen, "reused deadline vote")
                seen.add(sha)
                cells[trial["index"], trial["limit_ms"]]["cpu" + str(cpu)].append(receipt["result"]["status"])
    return cells


def deadlines(cells, schedules):
    """Only the last two votes on each CPU determine each label and bracket."""
    stats = Counter()
    for i, (a, b) in enumerate(zip(schedules["forward"], schedules["reverse"], strict=True)):
        lower, upper = 0, None
        for ms in votes.limits.LIMITS:
            cell = cells[i, ms]
            later = set(cell["cpu2"][1:] + cell["cpu0"][1:])
            if len(later) != 1:
                continue
            limit = ms * 1_000_000
            timeout = votes.TLE in later
            if timeout:
                lower = max(lower, limit)
            elif upper is None or limit < upper:
                upper = limit
            stats["held"] += 1
            for d, row in zip(metrics.DIRECTIONS, (a, b), strict=True):
                stats[d + "_correct"] += timeout == (row["estimates"][0] > limit)
        if upper is not None and 0 < lower < upper:
            stats["bracketed"] += 1
            for d, row in zip(metrics.DIRECTIONS, (a, b), strict=True):
                stats[d + "_both"] += lower < row["estimates"][0] <= upper
    return stats


def comparisons(groups, key):
    """A single reading per pass, scored against the later 15 native runs on its paired CPU."""
    ratios, slowdowns = {}, {}
    for axis, rows in groups.items():
        results = metrics.first_runs(rows, choices=axis == "algorithms")
        agreed = results["agreed"]
        ratios[axis] = dict(order=agreed[key]["both"], agreed=agreed["n"], n=results["n"],
                            within=results[key]["worse_of_two"]["within"]["130"])
        for cutoff, tests in results.get("slowdowns", {}).items():
            slowdowns[cutoff] = dict(far=tests["slower"], detected=tests[key]["detected"],
                                     near=tests["closer"], below=tests[key]["closer"],
                                     reversed=tests[key]["opposite_on_either_core"])
    # Opposite changes across workloads can cancel in the pooled totals.
    problems = defaultdict(list)
    for pair in groups["algorithms"]:
        problems[pair["problem"]].append(pair)
    missed = {}
    for problem, pairs in problems.items():
        threshold = metrics.first_runs(pairs, choices=True)["slowdowns"]["200"]
        losses = threshold["slower"] - threshold[key]["detected"]
        if losses:
            missed[problem] = losses
    return dict(ratios=ratios, slowdowns=slowdowns, missed_2x=missed)


def score(data, expected_altered_sha, *, expected_cpu=1):
    """Check another local capture with the same design and explicitly identified candidate."""
    records = validate(data, expected_altered_sha, expected_cpu=expected_cpu)
    refs = direct()
    scores = {arm: dict(cpu_ns=0, wall_ns=0, deadlines=Counter()) for arm in ARMS}
    pairs = {arm: defaultdict(list) for arm in ARMS}
    winners = defaultdict(list)
    for name, panel in PANELS.items():
        cells = deadline_cells(panel)
        for arm, result in scores.items():
            schedules = {}
            for direction, runs in refs[panel.name].items():
                schedules[direction] = []
                for ref in runs:
                    obs = records[name, ref["case"], arm, direction]
                    result["cpu_ns"] += obs["cpu_ns"]
                    result["wall_ns"] += obs["wall_ns"]
                    work = obs["instructions"] + obs["movs_bytes"] + obs["stos_bytes"]
                    schedules[direction].append(dict(ref, work=work, estimates=[obs["estimate_ns"]]))
            indexed = metrics.indexed(schedules["forward"], schedules["reverse"], panel)
            for key, axis in metrics.AXES.items():
                pairs[arm][key].extend(metrics.contrast(a, b) for a, b in metrics.neighbors(indexed, axis))
            result["deadlines"].update(deadlines(cells, schedules))
            specs = [row["spec"] for row in schedules["forward"]]
            winners[arm].extend(dict(r, panel=name) for r in votes.holdout_pairs(specs, cells, schedules))
    for arm, result in scores.items():
        result.update(comparisons(pairs[arm], "durante"), winners=votes.single_winners(winners[arm]))
    return dict(authority="diagnostic_only", header=data["header"], launches=len(records),
                limits_ms=votes.limits.LIMITS, first_cpu=comparisons(pairs["control"], "cpu"), scores=scores)


def registered_score():
    require(benchmark.sha(ARCHIVE.read_bytes()) == ARCHIVE_SHA256, "different paired archive")
    data = revision.read(ARCHIVE)
    require(model.fingerprint(data) == PIN, "different paired measurements")
    return score(data, walk_measure.COMBINED)


if __name__ == "__main__":
    print(json.dumps(registered_score(), indent=2, allow_nan=False))
