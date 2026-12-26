"""Compare one experimental client with the same installed library on ten target-ready problems."""
from collections import Counter
import json

from . import (default_model as model, trial_checked_recordings, trial_checked_windows,
               trial_client_comparison as comparison, trial_compute_repeat as repeat,
               trial_deadline_conflicts as conflicts, trial_indexed_results, trial_join_recordings,
               trial_join_windows, trial_judge_grid, trial_links_results, trial_native_cost, trial_owner_recordings,
               trial_owner_windows, trial_ready, trial_ready_clients as clients, trial_ready_window_results as windows,
               trial_ready_windows, trial_saved_score)
from collect import require


WINDOWS = ((trial_ready_windows, windows.read), (trial_owner_windows, trial_owner_recordings.read),
           (trial_checked_windows, trial_checked_recordings.read), (trial_join_windows, trial_join_recordings.read))
LIMITS = (2, 4, 8, 16, 32, 64, 128, 256)


def extend(target, values):
    require(target.keys().isdisjoint(values), "overlapping target-ready cases")
    target.update(values)


def add_reference(target, reference):
    for dest, batch in zip(target, reference, strict=True):
        extend(dest, batch)


def collect(source, registrations, window_plans):
    """Verify each response once, even for the two groups sharing a window archive."""
    panels = {key: source.PANELS[key] for key in registrations}
    plan = clients.verify_plan(panels, registrations, source.CLIENTS)
    groups = len(registrations)
    require(groups and (plan["problems"], plan["cases"]) == (2 * groups, 64 * groups) and
            tuple(batch for grid, _ in window_plans for batch in grid.BATCHES) ==
            tuple(study.BATCH for study in registrations.values()), "different target-ready coverage")
    seen = set()
    sources = dict(original={k: Counter() for k in ("native", "repeat", "metered")},
                   windows={k: Counter() for k in ("original", "repeat")})
    readings = {arm: {} for arm in comparison.CLIENTS}
    times = {arm: {} for arm in comparison.CLIENTS}
    first, second = ({}, {}), ({}, {})
    for study in registrations.values():
        names, data, direct, again, meta = trial_links_results.collect(source=source, registration=study, seen=seen)
        require(meta["server"] == trial_ready.SERVER and meta["installed"] == model.R1_CLIENT
                and meta["model_sha256"] == model.FROZEN_SHA256 and meta["worker_cpus"] == (0, 2)
                and direct["clients"] == source.CLIENTS and direct["cpus"] == (4, 6)
                and direct["registration"] == study.DIRECT and study.BATCH.deadlines == LIMITS
                and len(names) == 64 and direct["launches"] == 1536, "different target-ready recording")
        for phase, counts in meta["sources"].items():
            sources["original"][phase].update(counts)
        for arm in comparison.CLIENTS:
            extend(readings[arm], data["readings"][arm])
            extend(times[arm], data["times"][arm])
        add_reference(first, (data["votes"], data["native"]))
        add_reference(second, again)
    require(len(seen) == 6400 * groups, "incomplete original recordings")

    middle = {"original": ({}, {}), "repeat": ({}, {})}
    for grid, reader in window_plans:
        require(grid.DEADLINES == (*windows.LIMITS, windows.CONTROL), "different intermediate limits")
        _, specs = grid.registered()
        for phase, target in middle.items():
            reference, counts = windows.capture(phase, specs, seen, reader=reader)
            sources["windows"][phase].update(counts)
            add_reference(target, windows.select(reference, reference[1].keys(), windows.LIMITS))
    require(len(seen) == 10240 * groups, "incomplete intermediate recordings")

    panels = {}
    deadlines = dict(original=LIMITS, windows=windows.LIMITS)
    for key, (initial, again) in (("original", (first, second)), ("windows", tuple(middle.values()))):
        votes, native = initial
        expected = {(n, ms) for n in readings["installed"] for ms in deadlines[key]}
        require(native.keys() == again[1].keys() == readings["installed"].keys()
                and votes.keys() == again[0].keys() == expected, "different target-ready grids")
        panels[key] = dict(votes=votes, native=native, readings=readings, times=times), again
    meta = dict(authority="diagnostic_only", trusted_verdict_eligible=False, development_only=True,
                clients=dict(installed=model.R1_CLIENT, **source.CLIENTS), model_sha256=model.FROZEN_SHA256,
                server=trial_ready.SERVER, worker_cpus=(0, 2), direct_cpus=(4, 6), sources=sources,
                unique_streams=len(seen), deadlines_ms=deadlines, control_ms=windows.CONTROL,
                problems=plan["problems"], cases=plan["cases"])
    return meta, panels


def recordings():
    require(len(clients.REGISTRATIONS) == 5, "different target-ready coverage")
    return collect(clients, clients.REGISTRATIONS, WINDOWS)


def conversion_limits(rows):
    """Apply the same conversion across all included problems and limits, without fitting any prices."""
    observations = [dict(program=r["program"], limit_ms=r["ms"], peaks=r["peaks_ns"], native=r["pooled"])
                    for r in rows]
    return {arm: dict(**conflicts.bound(observations, arm), bands=trial_judge_grid.bands(observations, arm))
            for arm in comparison.CLIENTS}


def evaluate(data, again):
    readings = data["readings"]
    replay = repeat.evaluate(readings, (data["votes"], data["native"]), again)
    limits = conversion_limits(replay["rows"])
    pooled = replay["results"]["pooled"]["submissions"]
    for arm, bound in limits.items():
        correct = pooled["correct_out_of_four"][arm]
        require((bound["settled"], bound["current_errors"]) == (sum(correct), correct[0]),
                "different pooled submission counts")
    times = {n: {arm: values[n] for arm, values in readings.items()} for n in data["native"]}
    changes = {arm: trial_indexed_results.changes(replay, times, baseline=arm) for arm in ("installed", "base")}
    return dict(**replay, conversion_limits=limits, changes=changes)


def report(panels, cost):
    original, _ = panels["original"]
    targets = {n: sum(times) for n, times in original["native"].items()}
    timings = comparison.summarize(set(targets), targets, original["readings"], original["votes"])["timings"]
    grids = {key: evaluate(*panel) for key, panel in panels.items()}
    combined = conversion_limits(grids["original"]["rows"] + grids["windows"]["rows"])
    for arm in clients.CLIENTS:
        require(sum(original["times"][arm].values()) == cost["overall"]["clients"][arm]["cpu_ns"],
                "different direct CPU totals")
    stability = trial_saved_score.cost_by_problem(original["times"])
    return dict(timings=timings, grids=grids, combined_limits=combined,
                direct_cost=cost, direct_stability=stability)


def score():
    meta, panels = recordings()
    return dict(**meta, **report(panels, trial_native_cost.ready_score(clients)))


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
