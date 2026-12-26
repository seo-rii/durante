"""Test whether identical installed reports still have opposite verdicts in a new native recording."""
import json

from . import (trial_counters, trial_grid_results as grid, trial_report_limits as limits,
               trial_report_recheck as study, trial_submissions, trial_window_repeat as repeat,
               trial_window_results as windows)
from collect import require


PINS = {
    0: "63587dbc3971a515be777502d8c90977fbcfda8cf2413f5b6295a743c415004e",
    2: "8b4bc0af33777e1cf98443e35730fb119ca1eb969a42580835fb6c8689912a64",
}


def read(cpu):
    require(type(cpu) is int and cpu in PINS, "unregistered report recheck CPU")
    return trial_counters.pinned(f"report-recheck-cpu{cpu}.json.gz", PINS[cpu])


def compare(full, first, second):
    pooled = repeat.combine(first, second)
    results, answers = {}, {}
    for key, (votes, _) in (("original", first), ("repeat", second), ("pooled", pooled)):
        decisions = {item: trial_submissions.reference([cell]) for item, cell in votes.items()}
        answers[key] = decisions
        results[key] = dict(excluded=sum(v is None for v in decisions.values()), **limits.compare(full, decisions))

    conflicts = results["original"]["all_runs"]["conflicts"]
    study.verify(conflicts)
    targets = sorted({(n, row["ms"]) for row in conflicts for n in (*row["passed"], *row["timed_out"])})
    rows = [dict(case=n, ms=ms, **{key: a[n, ms] for key, a in answers.items()},
                 original_ns=first[1][n], repeat_ns=second[1][n]) for n, ms in targets]
    return dict(results=results, targets=rows, control_change=windows.drift(full.keys(), first[1], second[1]))


def references(data):
    """Recover the same two selected vote grids for installed and direct comparisons."""
    selected = dict(grids=study.GRIDS)
    specs = study.recheck.registered(selected)
    names = [s["case"] for s in specs]
    first = ({(n, ms): data["votes"][n, ms] for n in names for ms in study.GRIDS[n.split("/", 1)[0]]},
             {n: data["native"][n] for n in names})
    captures = [read(cpu) for cpu in limits.candidate.WORKER_CPUS]
    second = windows.receipts(specs, captures, seen=grid.original_receipts(selected))
    return first, second


def score():
    data, reports = limits.original()
    first, second = references(data)
    full = {n: reports[n] for n in first[1]}
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, installed=limits.model.R1_CLIENT,
                server=limits.worker.SERVER, conflicts=study.CONFLICTS_SHA256, grids=study.GRIDS,
                cases=len(full), native_launches=6 * len(second[0]), worker_receipts=4 * len(full),
                **compare(full, first, second))


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
