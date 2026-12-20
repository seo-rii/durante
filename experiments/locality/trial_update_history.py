"""Recheck the frozen motion client on previous inputs and two independent runs of selected limits."""
from collections import Counter, defaultdict
import json

from . import (default_model as model, trial_candidate as candidate, trial_change_score as change,
               trial_client_comparison as comparison, trial_update_pairs as pairs, trial_update_score as study,
               trial_v15r1 as worker, trial_window_repeat as repeat, trial_window_results as windows,
               trial_window_speed as speed, worker_clock)
from collect import require


def check_selection(specs, direct):
    """Selection uses the installed predictions. The executable and both streams must still match."""
    inputs = sorted((dict(name=s["case"], binary=s["binary_sha256"], stdin=s["input_sha256"],
                          stdout=s["expected_sha256"]) for s in specs), key=lambda s: s["name"])
    names = {s["name"] for s in inputs}
    require(len(inputs) == len(names) and model.fingerprint(inputs) == speed.PANEL.registration
            and [s for s in direct if s["name"] in names] == inputs, "different selected programs or streams")


def selected_limits(groups, data, source):
    selection, specs = windows.replay.registered()
    check_selection(specs, source.cases("paired"))
    windows.original(selection, groups, data)
    scores = {}
    observed = repeat.measurements(specs)
    for key, evidence in zip(("first", "repeat", "pooled"), observed, strict=True):
        targets, rows, parts = windows.examine(selection, specs, dict(data, changed={}), *evidence,
                                               clients=comparison.CLIENTS, runs=2 if key == "pooled" else 1)
        predictions = {label: comparison.decisions(items) for label, items in parts.items()}
        counts = windows.counts(targets.values())
        require(predictions["targeted"]["correct_out_of_four"]["installed"]
                == [counts["confirmed"], 0, 0, 0, counts["refuted"]], "different installed window references")
        scores[key] = dict(submissions=len(rows), matched=counts, predictions=predictions)
    return dict(requests=windows.replay.REQUESTS_SHA256, inputs=len(specs), problems=len(selection["grids"]),
                native_launches=12 * len(observed[0][0]), **scores)


def collect(frozen, *, source=pairs, schedules=change.TRANSFER):
    batches, installed, _ = candidate.acquire(frozen, schedules)
    cohorts, direct = defaultdict(set), {}
    merged = dict(votes={}, targets={}, native={}, readings={arm: {} for arm in comparison.CLIENTS},
                  times={arm: {} for arm in comparison.CLIENTS})
    # Only the first two transfers share the paired archive with history.
    extras = {key: {key: batches.pop(key)} for _, key in schedules if key not in ("unseen", "prospective")}
    for key, selected in {"paired": batches, **extras}.items():
        names, data, direct[key] = study.collect(key, selected, frozen, source=source)
        for group, cases in names.items():
            cohorts[group if group in worker.TRANSFERS else "history"].update(cases)
        require(merged["targets"].keys().isdisjoint(data["targets"]), "duplicate comparison case")
        for field in ("targets", "native", "votes"):
            merged[field].update(data[field])
        for field in ("readings", "times"):
            for arm in comparison.CLIENTS:
                merged[field][arm].update(data[field][arm])
    require(set(cohorts) == {"history", *(name for _, name in schedules)}
            and sum(map(len, cohorts.values())) == len(merged["targets"])
            and sum(merged["times"]["installed"].values()) == installed["metered_cpu_ns"]
            and sum(merged["targets"].values()) == installed["acquisition"]["native_total_x2_ns"],
            "different comparison coverage or cost")
    return cohorts, merged, direct


def report(groups, data, direct, source):
    paired = set().union(*(groups[key] for key in ("history", "unseen", "prospective")))
    results = {k: study.summarize(names, **data) for k, names in dict(groups, paired=paired).items()}
    totals = Counter()
    for panel in direct.values():
        totals.update({arm: amounts["cpu_ns"] for arm, amounts in panel["cost"]["combined"]["total"].items()})
    cost = dict(cases=sum(panel["cost"]["combined"]["cases"] for panel in direct.values()),
                launches=sum(panel["launches"] for panel in direct.values()), metered_cpu_ns=totals,
                ratio=totals["plus"] / totals["base"])
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clients=dict(installed=model.R1_CLIENT, **source.CLIENTS), clock=worker_clock.WORKER._asdict(),
                server=worker.SERVER, worker_cpus=candidate.WORKER_CPUS, direct=direct, direct_cost=cost,
                worker_receipts=4 * len(data["targets"]),
                native_launches=sum(len(row) for cell in data["votes"].values() for row in cell.values()),
                original=results, selected=selected_limits(groups, data, source))


def score(*, source=pairs):
    return report(*collect(model.read_model(), source=source), source)


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
