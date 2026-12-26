"""Compare both direct clients with the installed clock on the independently registered problems."""
import json

from . import (default_model as model, trial_links_grid as study, trial_links_worker as worker,
               trial_tested_pairs as clients, trial_timeout_inputs as causes, trial_update_score as updates)
from collect import require


def collect(*, source=clients, registration=study, acquire=worker.acquire):
    """Compare direct runs with both native recordings from a single server."""
    frozen = model.read_model()
    groups, second, _, meta = acquire(frozen)
    key = registration.GROUPS[1]
    require(groups.keys() == {key} and meta["requests"] == registration.BATCH.registration,
            "different worker study")
    sets, data, direct = updates.collect(key, groups, frozen, source=source)
    names = sets[key]
    require(names == {s["name"] for s in registration.cases()} and len(names) == direct["cost"]["combined"]["cases"],
            "different direct and worker inputs")
    return names, data, direct, second, meta


def score(*, source=clients, registration=study, acquire=worker.acquire):
    names, data, direct, second, meta = collect(source=source, registration=registration, acquire=acquire)
    replay, inputs = causes.compare_repeat(names, data, registration.BATCH, second)
    summary = updates.summarize(names, **data)
    require(replay["native_launches"] == meta["native_launches"], "different replay coverage")
    for unit in ("input_limits", "submissions"):
        require(replay["results"]["original"][unit] == summary[unit], "different original predictions")
    problems = {p: updates.summarize({n for n in names if n.startswith(p + "/")}, **data)
                for p in registration.BATCH.studies}
    times = {n: dict(native=data["native"][n], repeat=second[1][n],
                     **{arm: values[n] for arm, values in data["readings"].items()}) for n in sorted(names)}
    return dict(**meta, direct=direct, summary=summary, problems=problems, replay=replay, timeout_inputs=inputs,
                times_ns=times)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
