"""Repeat all large, unanimous installed errors at their actual native deadlines."""
from collections import defaultdict

from . import (default_model as model, trial_deadline_conflicts as conflicts, trial_judge_grid as grid,
               trial_window_replay as replay)
from .device_votes import AC, TLE
from collect import require


PLAN_SHA256 = "6183946b17f84820e248d2d56970fe7aafac7783e0fbb455fdadb01eed516ed2"


def plan(rows):
    """Test every original limit still wrong after moving all four estimates twofold toward the limit."""
    seen, targets = set(), []
    highest, grids = defaultdict(int), defaultdict(set)
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("peaks"), dict) and "native" in row,
                "missing deadline data")
        program, ms, actual = row.get("program"), row.get("limit_ms"), row["native"]
        values = row["peaks"].get("worker")
        require(isinstance(program, str) and program.count("/") == 1 and all(program.split("/"))
                and type(ms) is int and ms > 0 and (program, ms) not in seen and actual in (None, AC, TLE)
                and isinstance(values, list) and len(values) == 4 and all(type(t) is int and t > 0 for t in values),
                "invalid or duplicate grid entry")
        seen.add((program, ms))
        problem = program.split("/", 1)[0]
        highest[problem] = max(highest[problem], ms)
        limit = ms * 1_000_000
        if (actual == TLE and 2 * max(values) <= limit) or (actual == AC and min(values) > 2 * limit):
            targets.append(dict(program=program, ms=ms, native=actual, peaks_ns=values))
            grids[problem].add(ms)
    targets.sort(key=lambda r: (r["program"], r["ms"]))
    return dict(targets=targets, grids={k: sorted(v | {highest[k]}) for k, v in sorted(grids.items())})


def original():
    groups, _, _ = grid.trial_candidate.acquire(model.read_model(), grid.SCHEDULES)
    return grid.collect(groups)


def selection(data=None):
    if data is None:
        data = original()
    selected = plan(conflicts.initial(set(data["native"]), dict(data, changed={})))
    require(model.fingerprint(selected) == PLAN_SHA256, "different severe error selection")
    return selected


def registered(selected):
    """Use the original hashes, including all other programs on each selected problem."""
    specs = []
    for name, batch, rows in replay.panels(selected["grids"]):
        deadlines = selected["grids"][name]
        require(set(deadlines) <= set(batch.deadlines) and max(deadlines) == max(batch.deadlines),
                "changed original deadline grid")
        for spec in rows:
            fixed = dict(zip(batch.deadlines, spec["fixed"], strict=True))
            specs.append(dict(spec, fixed={ms: fixed[ms] for ms in deadlines}))
    return specs


def capture(args, selected):
    specs = registered(selected)
    if args.prepare:
        replay.prepare(args.prepare, selected["grids"])
        rows = replay.requests(args.prepare, selected["grids"])
        require(rows == [dict(case=s["case"], fixed=list(s["fixed"].values())) for s in specs],
                "different original packet or deadline")
        print(model.fingerprint(selected))
    else:
        replay.check_capture(args, selected, specs)


def main():
    args = replay.arguments(__doc__, register=False)
    capture(args, selection())


if __name__ == "__main__":
    main()
