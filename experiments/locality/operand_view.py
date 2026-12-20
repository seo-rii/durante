"""Render the offline Korean viewer for the paired update experiments."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from . import (default_model as model, row_view, trial_candidate as candidate, trial_operands,
               trial_submissions, trial_update_score as study, trial_v15r1 as worker, window_view)
from collect import require


LIMITS = worker.OPERAND_SET.deadlines
CLIENTS = dict(installed=model.R1_CLIENT, **trial_operands.CLIENTS)


def programs(group, names, data, *, limits=LIMITS):
    """Keep all six votes for display and use the four held-out votes for verdicts."""
    readings, costs, votes = data["readings"], data["times"], data["votes"]
    require(names and names == data["native"].keys() and readings.keys() == costs.keys() == CLIENTS.keys()
            and all(readings[k].keys() == costs[k].keys() == names for k in CLIENTS),
            "unmatched operand observations")
    require(votes.keys() == {(name, ms) for name in names for ms in limits}, "different operand grid")
    builds = defaultdict(list)
    for name in sorted(names):
        parts = name.split("/", 2)
        require(len(parts) == 3, "incomplete operand label")
        for part in parts:
            row_view.check_name(part)
        problem, build, sample = parts
        builds[problem, build].append((name, sample))

    for (problem, build), cases in builds.items():
        inputs = []
        for name, sample in cases:
            cells = [votes[name, ms] for ms in limits]
            inputs.append(dict(sample=sample, native=window_view.times(data["native"][name]),
                               cost={k: row_view.exact(costs[k][name]) for k in CLIENTS},
                               votes=[window_view.encode(cell) for cell in cells],
                               actual=[trial_submissions.reference([cell]) for cell in cells],
                               **{k: window_view.times(readings[k][name]) for k in CLIENTS}))
        actual = [trial_submissions.reference([votes[name, ms] for name, _ in cases]) for ms in limits]
        yield dict(group=group, problem=problem, build=build, actual=actual, inputs=inputs, limits=list(limits))


def payload():
    frozen = model.read_model()
    schedules = [worker.KEYSLOTS, worker.UPDATES, worker.OPERANDS]
    groups, _, _ = candidate.acquire(frozen, schedules, history=False)
    require(groups.keys() == {key for _, key in schedules}, "different operand panels")
    items = []
    for _, key in reversed(schedules):
        sets, data, direct = study.collect(key, {key: groups[key]}, frozen, source=trial_operands)
        expected = {f"{problem}/{label}" for problem, panel in worker.TRANSFERS[key].studies.items()
                    for label in panel.labels()}
        require(sets == {key: expected} and direct["clients"] == trial_operands.CLIENTS,
                "different operand inputs or clients")
        items.extend(programs(key, expected, data))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clients=CLIENTS, limits=list(LIMITS), programs=items)


def compute_payload():
    """Retain each problem's original deadlines and only the direct runs matched to worker inputs."""
    from . import long_worker, trial_compute_pairs as source, trial_judge_grid as grid, trial_update_history

    groups, data, _ = trial_update_history.collect(model.read_model(), source=source,
                                                   schedules=(*grid.SCHEDULES, worker.COMPUTE))
    fresh = groups["compute"]
    deadlines = defaultdict(set)
    for name, ms in data["votes"]:
        deadlines[name.split("/", 1)[0]].add(ms)
    batches = defaultdict(set)
    for name in data["native"]:
        limits = tuple(sorted(deadlines[name.split("/", 1)[0]]))
        require(limits in (LIMITS, long_worker.SUSTAINED_LIMITS), "unexpected compute deadlines")
        batches["compute" if name in fresh else "earlier", limits].add(name)
    items = []
    for (group, limits), names in batches.items():
        matched = {k: {arm: {n: rows[n] for n in names} for arm, rows in data[k].items()}
                   for k in ("times", "readings")}
        matched["native"] = {n: data["native"][n] for n in names}
        matched["votes"] = {key: cell for key, cell in data["votes"].items() if key[0] in names}
        items.extend(programs(group, names, matched, limits=limits))
    items.sort(key=lambda p: (p["problem"], p["build"]))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clients=dict(installed=model.R1_CLIENT, **source.CLIENTS), fresh="compute",
                limits=sorted(set().union(*deadlines.values())), programs=items)


def html(*, compute=False):
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    require(template.count("__PAYLOAD__") == 1, "unexpected operand template")
    data = json.dumps(compute_payload() if compute else payload(), ensure_ascii=False, allow_nan=False,
                      separators=(",", ":"))
    return template.replace("__PAYLOAD__", data.replace("<", r"\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compute", action="store_true", help="compare the compute change across all 73 problems")
    print(html(compute=parser.parse_args().compute))
