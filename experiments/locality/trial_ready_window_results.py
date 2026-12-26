"""Replay the same estimates at four common limits on the target-ready worker."""
from collections import Counter
import json

from . import (default_model as model, trial_client_comparison as comparison,
               trial_compute_repeat as repeat, trial_counters, trial_gather_pairs,
               trial_links_grid, trial_links_results, trial_ready, trial_ready_windows as plan,
               trial_routing_sum, trial_timeout_inputs, trial_window_repeat, trial_window_results as windows)
from collect import require

REGISTRATIONS = (trial_links_grid, trial_routing_sum)
LIMITS = plan.DEADLINES[:-1]
CONTROL = plan.DEADLINES[-1]
PINS = {
    "original": {
        0: "bb04492f94876bf8364b52f29cc7389886310372da47c859c23fee3b3370b14c",
        2: "1637717496ed23886864e613eb5defcd948656a3d872755e13235a5bef34c967",
    },
    "repeat": {
        0: "4423435b1d8672b8bda3b3ec041ca66cad1c810c0674441cad2fe4ee1a01785b",
        2: "06c027c29c15e094450f5f2e0c6df12425ab4e84f4bee0ea49c075f933c2e602",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered window recording")
    name = "ready-windows" if phase == "original" else "ready-windows-repeat"
    return trial_counters.pinned(f"{name}-cpu{cpu}.json.gz", PINS[phase][cpu])


def capture(phase, specs, seen, *, reader=None):
    if reader is None:
        reader = read
    recordings = [reader(phase, cpu) for cpu in comparison.WORKER_CPUS]
    votes, times = windows.receipts(specs, recordings, seen=seen, server=trial_ready.SERVER)
    sources = Counter()
    for recording in recordings:
        sources.update(trial_ready.native_sources(recording))
    require(sum(sources.values()) == 6 * len(votes), "missing window CPU sources")
    require(all(all(t is not None for t in row) for row in times.values()), "censored window control")
    return (votes, times), sources


def select(reference, names, limits):
    """Select a complete rectangular subset and keep its uncensored times separate."""
    votes, times = reference
    cells = {key: row for key, row in votes.items() if key[0] in names and key[1] in limits}
    require(names and cells.keys() == {(n, ms) for n in names for ms in limits}
            and times.keys() >= names, "incomplete window selection")
    return cells, {n: times[n] for n in names}


def observations(registration, first, second, seen, *, source=trial_gather_pairs):
    """Keep the original measured estimates. Replace only the votes and native control times."""
    names, data, direct, prior, meta = trial_links_results.collect(
        source=source, registration=registration, seen=seen)
    require(meta["server"] == trial_ready.SERVER and direct["clients"] == source.CLIENTS,
            "different window estimates")
    original = select(first, names, LIMITS)
    repeated = select(second, names, LIMITS)
    drift = dict(original=windows.drift(names, data["native"], original[1]),
                 repeat=windows.drift(names, prior[1], repeated[1]),
                 between=windows.drift(names, original[1], repeated[1]))
    identity = dict(cases=len(names), direct_registration=direct["registration"],
                    prior_registration=meta["requests"], prior_streams=meta["unique_streams"],
                    control_change=drift)
    values = dict(readings=data["readings"], times=data["times"], votes=original[0], native=original[1])
    return values, repeated, identity


def recordings(*, source=trial_gather_pairs, registrations=REGISTRATIONS, plan=plan, reader=None,
               development_only=True):
    """Match the declared worker batches in order before opening either recording."""
    require(type(development_only) is bool, "invalid window development flag")
    require(plan.DEADLINES == (*LIMITS, CONTROL) and all(type(ms) is int for ms in plan.DEADLINES),
            "different window deadlines")
    require(registrations and tuple(r.BATCH for r in registrations) == plan.BATCHES
            and len({r.GROUPS[1] for r in registrations}) == len(registrations),
            "different window registrations")
    _, specs = plan.registered()
    require(specs and all(tuple(s["fixed"]) == plan.DEADLINES for s in specs), "different window request grid")
    seen = set()
    first, sources = capture("original", specs, seen, reader=reader)
    second, again = capture("repeat", specs, seen, reader=reader)
    launches = len(seen)
    require(launches == 12 * len(specs) * len(plan.DEADLINES), "missing window streams")
    groups, covered = {}, set()
    for registration in registrations:
        data, repeated, identity = observations(registration, first, second, seen, source=source)
        names = data["native"].keys()
        require(not covered.intersection(names), "overlapping window groups")
        covered.update(names)
        groups[registration.GROUPS[1]] = data, repeated, identity
    require(covered == first[1].keys() == second[1].keys() and
            len(seen) == launches + sum(meta["prior_streams"] for _, _, meta in groups.values()),
            "incomplete window comparison")
    meta = dict(authority="diagnostic_only", development_only=development_only, trusted_verdict_eligible=False,
                server=trial_ready.SERVER, installed=model.R1_CLIENT, clients=source.CLIENTS,
                model_sha256=model.FROZEN_SHA256, requests=plan.REQUESTS_SHA256, deadlines_ms=plan.DEADLINES[:-1],
                control_ms=plan.DEADLINES[-1], native_launches=launches, control_launches=12 * len(specs),
                sources=dict(original=sources, repeat=again), unique_streams=len(seen))
    return meta, groups


def group(data, repeated, identity):
    names = data["native"].keys()
    readings = data["readings"]
    original = data["votes"], data["native"]
    replay = repeat.evaluate(readings, original, repeated)
    by_limit = {ms: repeat.evaluate(readings, select(original, names, [ms]),
                                    select(repeated, names, [ms]))["results"] for ms in LIMITS}
    phases = dict(original=original, repeat=repeated, pooled=trial_window_repeat.combine(original, repeated))
    inputs = {key: trial_timeout_inputs.compare(votes, readings) for key, (votes, _) in phases.items()}
    return dict(**identity, by_limit=by_limit, timeout_inputs=inputs, **replay)


def score(**kwargs):
    meta, groups = recordings(**kwargs)
    return dict(**meta, groups={key: group(*panel) for key, panel in groups.items()})


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
