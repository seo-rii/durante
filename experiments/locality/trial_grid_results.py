"""Check whether errors outside a twofold margin recur on a second native recording."""
from collections import Counter, defaultdict
import json

from . import (phase_summary, trial_counters, trial_grid_recheck as recheck, trial_limits, trial_submissions,
               trial_v15r1 as worker, trial_window_repeat as repeat, trial_window_results as windows)
from .device_votes import AC, TLE
from collect import require


PINS = {
    0: "14034b59539facc8e9eeab5fdd03538d3b911c9ef952f574a2463dc0168cf1e0",
    2: "776010ed78a31f0c731995a522c0ec6665a4fcdceb0907a9b0636f4a7a50e0a5",
}


def read(cpu):
    require(type(cpu) is int and cpu in PINS, "unregistered recheck CPU")
    return trial_counters.pinned(f"grid-recheck-cpu{cpu}.json.gz", PINS[cpu])


def original_receipts(selected):
    """Prevent any repeated response from serving as independent evidence."""
    names = selected["grids"].keys()
    seen = set()
    for number in windows.comparison.WORKER_CPUS:
        sources = [trial_limits.read(number, b) for b in phase_summary.HISTORY.values() if b.studies.keys() & names]
        sources.extend(worker.read(k, number) for (k, _), b in worker.PAIRS if b.studies.keys() & names)
        for source in sources:
            seen.update(trial["receipt"]["sse_sha256"] for pair in source["rows"] for trial in pair["trials"])
    return seen


def decisions(selected, specs, data, fresh):
    """Require all held-out timeouts on one input, even if a different input failed in each run."""
    targets = {(t["program"], t["ms"]): t for t in selected["targets"]}
    by_program = defaultdict(list)
    original_votes, controls = {}, {}
    for spec in specs:
        name = spec["case"]
        problem, build, _ = name.split("/", 2)
        by_program[problem + "/" + build].append(name)
        controls[name] = data["native"][name]
        for ms in spec["fixed"]:
            original_votes[name, ms] = data["votes"][name, ms]
    original = original_votes, controls
    pooled = repeat.combine(original, fresh)
    rows = []
    for program, names in sorted(by_program.items()):
        limits = selected["grids"][program.split("/", 1)[0]]
        peaks = list(map(max, zip(*(data["readings"]["worker"][n] for n in names), strict=True)))
        for ms in limits:
            target = targets.get((program, ms))
            role = "targeted" if target else "controls" if ms == max(limits) else "others"
            statuses = {}
            for phase, (votes, _) in (("original", original), ("repeat", fresh), ("pooled", pooled)):
                statuses[phase] = trial_submissions.reference([votes[n, ms] for n in names])
            if target:
                require(target["native"] == statuses["original"] and target["peaks_ns"] == peaks,
                        "changed selection or prediction")
            hits = [n for n in names if trial_submissions.reference([pooled[0][n, ms]]) == TLE]
            rows.append(dict(program=program, ms=ms, role=role, peaks_ns=peaks, **statuses,
                             same_input_timeouts=hits,
                             control_projection=windows.classify([fresh[1][n] for n in names], ms)))
    require(sum(r["role"] == "targeted" for r in rows) == len(targets), "incomplete target schedule")
    return rows


def tally(rows, phase):
    counts = Counter()
    for row in rows:
        actual, ms, values = row[phase], row["ms"], row["peaks_ns"]
        if actual is None:
            counts["mixed"] += 1
        elif min(values) <= ms * windows.MS < max(values):
            counts["split_prediction"] += 1
        elif (max(values) <= ms * windows.MS) == (actual == AC):
            counts["correct"] += 1
        else:
            counts["missed_timeouts" if actual == TLE else "false_timeouts"] += 1
    return {k: counts[k] for k in ("correct", "missed_timeouts", "false_timeouts", "split_prediction", "mixed")}


def score():
    data = recheck.original()
    selected = recheck.selection(data)
    specs = recheck.registered(selected)
    captures = [read(cpu) for cpu in windows.comparison.WORKER_CPUS]
    fresh = windows.receipts(specs, captures, seen=original_receipts(selected))
    rows = decisions(selected, specs, data, fresh)
    report = {}
    for role in ("targeted", "others", "controls"):
        part = [r for r in rows if r["role"] == role]
        report[role] = {k: tally(part, k) for k in ("original", "repeat", "pooled", "control_projection")}
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, server=worker.SERVER,
                selection=recheck.PLAN_SHA256, problems=len(selected["grids"]), cases=len(specs),
                native_launches=6 * len(fresh[0]), outcomes=report, rows=rows,
                control_change=windows.drift(fresh[1].keys(), data["native"], fresh[1]))


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
