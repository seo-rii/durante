"""Compare direct clients and the installed clock against two native recordings."""
import argparse
import json

from . import (default_model as model, trial_gather_pairs, trial_links_grid as study, trial_links_worker as worker,
               trial_tested_pairs as clients, trial_timeout_inputs as causes, trial_update_score as updates)
from collect import require


def collect(*, source=clients, registration=study, seen=None):
    """Compare direct runs with both native recordings from a single server."""
    key = registration.GROUPS[1]
    require(key in source.PANELS and source.PANELS[key].registration == registration.DIRECT,
            "different worker study")
    frozen = model.read_model()
    groups, second, _, meta = worker.acquire(frozen, registration=registration, seen=seen)
    require(groups.keys() == {key} and meta["requests"] == registration.BATCH.registration,
            "different worker study")
    sets, data, direct = updates.collect(key, groups, frozen, source=source)
    names = sets[key]
    require(names == {s["name"] for s in registration.cases()} and len(names) == direct["cost"]["combined"]["cases"],
            "different direct and worker inputs")
    return names, data, direct, second, meta


def score(*, source=clients, registration=study):
    names, data, direct, second, meta = collect(source=source, registration=registration)
    replay, inputs = causes.compare_repeat(names, data, registration.BATCH, second)
    summary = updates.summarize(names, **data)
    require(replay["native_launches"] == meta["native_launches"], "different replay coverage")
    for unit in ("input_limits", "submissions"):
        require(replay["results"]["original"][unit] == summary[unit], "different original predictions")
    problems = {p: updates.summarize({n for n in names if n.startswith(p + "/")}, **data)
                for p in registration.BATCH.studies}
    times = {n: dict(native=data["native"][n], repeat=second[1][n],
                     **{arm: values[n] for arm, values in data["readings"].items()}) for n in sorted(names)}
    result = dict(**meta, direct=direct, summary=summary, problems=problems, replay=replay, timeout_inputs=inputs,
                  times_ns=times)
    if source is trial_gather_pairs:
        result["development_only"] = registration is study
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gather", choices=(clients.NEW, trial_gather_pairs.NEW),
                        help="compare the lookup client on the development or independent recording")
    args = parser.parse_args()
    if args.gather:
        batch = study if args.gather == clients.NEW else trial_gather_pairs.fresh
        report = score(source=trial_gather_pairs, registration=batch)
    else:
        report = score()
    print(json.dumps(report, indent=2, allow_nan=False))
