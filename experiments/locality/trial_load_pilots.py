"""Replay the development runs that preceded the two-load comparison."""
from dataclasses import replace
import json
from types import SimpleNamespace

from . import (default_model as model, trial_candidate as candidate, trial_client_comparison,
               trial_compute_repeat as repeat, trial_counters, trial_ready, trial_saved_update as saved,
               trial_timeout_inputs as causes, trial_update_score as updates, trial_v15r1 as worker)
from collect import require


PIN = "b1ad7caf2425abf50cf87e0e1fd016d2b75ca3f4c5de96d640f45d278156b52b"
CANDIDATES = {
    "pair": "d9a029b62091a63a2c8b98e7bd4ca2d27f39be1815ae0200733f1349d9d929fa",
    "cold": "b9640ca233db35fb1b70a32da11d731c95276c9bbeedec560ac692f47c822bbb",
    "changed": "53e7079ba866af53158ff29ab95d53641afc02d9a718b94f66f3944348f37c57",
    "page": "11e1b3632783050e17bae5be2dfc053e53279740fb60eb0c7890769c91696efd",
}


def comparison(name, captures):
    require(name in CANDIDATES and len(captures) == 2, "different development runs")
    base = saved.CLIENTS["plus"] if name == "pair" else CANDIDATES["pair"]
    clients = dict(base=base, plus=CANDIDATES[name])
    panel = replace(saved.PANELS["reuse"], clients=clients, cpus=(0, 2))
    runs = dict(zip(panel.cpus, captures, strict=True))
    return SimpleNamespace(CLIENTS=clients, PANELS={"reuse": panel}, cases=saved.cases,
                           read=lambda key, cpu: runs[cpu])


def score():
    archive = trial_counters.pinned("load-pilots.json.gz", PIN)
    require(archive.keys() == CANDIDATES.keys(), "different development clients")
    frozen = model.read_model()
    groups, _, _ = candidate.acquire(frozen, [worker.REUSE], history=False)
    second = repeat.repeated(pair=worker.REUSE, reader=repeat.read_reuse)
    ready, _, _ = trial_ready.acquire(frozen, set(), ready=True)
    studies = {}
    for name in CANDIDATES:
        source = comparison(name, archive[name])
        sets, data, cost = updates.collect("reuse", groups, frozen, source=source)
        names = sets["reuse"]
        outcomes, inputs = causes.compare_repeat(names, data, worker.REUSE_SET, second)
        # Keep the installed estimates with the matching worker. Only the
        # bare client readings are shared across these two references.
        readings = dict(data["readings"], installed=ready["readings"]["worker"])
        targets = {n: sum(t) for n, t in ready["native"].items()}
        checks = trial_client_comparison.summarize(names, targets, readings, ready["votes"])
        studies[name] = dict(direct=cost, results=outcomes["results"], timeout_inputs=inputs,
                             ready=dict(**checks, timeout_inputs=causes.compare(ready["votes"], readings)))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, development_only=True,
                model_sha256=model.FROZEN_SHA256, studies=studies)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
