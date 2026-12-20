"""Render a self-contained Korean explorer for registered submission deadlines."""
from collections import defaultdict
import json
from pathlib import Path

from . import (row_view, trial_change_score, trial_deadline_conflicts as conflicts,
               trial_submissions, trial_window_replay as replay, trial_window_results as results)
from .device_votes import AC, TLE
from collect import require


def encode(cell):
    """Three votes on CPU 0, then three on CPU 2. Keep the baselines in positions 0 and 3."""
    require(cell.keys() == {"cpu0", "cpu2"} and all(len(row) == 3 for row in cell.values()),
            "different vote count")
    votes = [v for key in trial_submissions.CPUS for v in cell[key]]
    require(all(v in (AC, TLE) for v in votes), "invalid worker verdict")
    return "".join("1" if v == TLE else "0" for v in votes)


def decision(ms, role, cells):
    require(type(ms) is int and 0 < ms <= replay.worker.LIMIT and cells, "invalid display deadline")
    return dict(ms=ms, role=role, votes=list(map(encode, cells)), actual=trial_submissions.reference(cells))


def times(values, *, censored=False):
    require(len(values) == 4 and all((v is None and censored) or type(v) is int and 0 < v < 2**53 for v in values),
            "invalid display duration")
    return values


def programs(groups, data, selection, new, controls):
    """Show separate denominators for the independent test, selected cases, and known problems."""
    original = defaultdict(set)
    for name, ms in data["votes"]:
        original[name].add(ms)
    extra = defaultdict(set)
    for name, ms in new:
        extra[name].add(ms)
    require(set(extra) == set(controls) <= set(original), "unmatched replays")
    estimates = dict(data["readings"], **{k + "_adjusted": v for k, v in data["changed"].items()})
    shown = set()
    for cohort, items in groups.items():
        builds = defaultdict(list)
        for name in sorted(items):
            row_view.check_name(name)
            problem, build, sample = name.split("/", 2)
            builds[problem + "/" + build].append((name, sample))
        for program, inputs in sorted(builds.items()):
            problem, build = program.split("/")
            require(program not in shown, "duplicate display program")
            shown.add(program)
            current = original[inputs[0][0]]
            reopened = selection["grids"].get(problem, [])
            require(current and all(original[n] == current and extra[n] == set(reopened) for n, _ in inputs),
                    "incomplete display grid")
            target = selection["targets"].get(program)
            cases = [dict(name=sample, old=times(data["native"][n]),
                          control=times(controls[n], censored=True) if reopened else None,
                          predictions={k: times(estimates[k][n]) for k in results.CLIENTS})
                     for n, sample in inputs]
            runs = [decision(ms, cohort, [data["votes"][n, ms] for n, _ in inputs]) for ms in sorted(current)]
            for ms in reopened:
                role = "controls" if ms == reopened[-1] else "targeted" if target and ms == target["ms"] else "others"
                runs.append(decision(ms, role, [new[n, ms] for n, _ in inputs]))
            yield dict(problem=problem, build=build, control_ms=max(current), target=target, cases=cases, runs=runs)


def payload():
    selection, specs = replay.registered()
    captures = [results.read(cpu) for cpu in results.comparison.WORKER_CPUS]
    votes, controls = results.receipts(specs, captures)
    groups, data = trial_change_score.collect()
    results.original(selection, groups, data)
    targets, rows, _ = results.examine(selection, specs, data, votes, controls)
    items = list(programs(groups, data, selection, votes, controls))
    selected = {(p["problem"] + "/" + p["build"], r["ms"]): (r["role"], r["actual"])
                for p in items for r in p["runs"] if r["role"] in ("targeted", "others", "controls")}
    require(len(selected) == len(rows) and len(targets) == len(selection["targets"])
            and all(selected[r["program"], r["limit_ms"]] == (r["role"], r["native"]) for r in rows),
            "different display decisions")
    bounds = {group: {arm: value["all_wrong"] for arm, value in study.items()}
              for group, study in conflicts.evaluate(groups, data, rows).items() if group != "combined"}
    return dict(programs=items, bounds=bounds, authority="diagnostic_only", trusted_verdict_eligible=False,
                request_sha256=replay.REQUESTS_SHA256, model_sha256=results.model.FROZEN_SHA256)


def html():
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    require(template.count("__PAYLOAD__") == 1, "unexpected window template")
    data = json.dumps(payload(), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace("__PAYLOAD__", data.replace("<", r"\u003c"))


if __name__ == "__main__":
    print(html())
