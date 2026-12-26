"""Compare both direct clients with the installed clock on the independently registered problems."""
import json

from . import (default_model as model, trial_links_grid as study, trial_links_worker as worker,
               trial_tested_pairs as clients, trial_timeout_inputs as causes, trial_update_score as updates)
from collect import require


def collect():
    frozen = model.read_model()
    groups, second, _, meta = worker.acquire(frozen)
    sets, data, direct = updates.collect(clients.NEW, groups, frozen, source=clients)
    names = sets[clients.NEW]
    require(names == {s["name"] for s in study.cases()} and len(names) == direct["cost"]["combined"]["cases"],
            "different direct and worker inputs")
    return names, data, direct, second, meta


def score():
    names, data, direct, second, meta = collect()
    replay, inputs = causes.compare_repeat(names, data, study.BATCH, second)
    summary = updates.summarize(names, **data)
    require(replay["native_launches"] == meta["native_launches"], "different replay coverage")
    for unit in ("input_limits", "submissions"):
        require(replay["results"]["original"][unit] == summary[unit], "different original predictions")
    problems = {p: updates.summarize({n for n in names if n.startswith(p + "/")}, **data)
                for p in study.BATCH.studies}
    times = {n: dict(native=data["native"][n], repeat=second[1][n],
                     **{arm: values[n] for arm, values in data["readings"].items()}) for n in sorted(names)}
    return dict(**meta, direct=direct, summary=summary, problems=problems, replay=replay, timeout_inputs=inputs,
                times_ns=times)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
