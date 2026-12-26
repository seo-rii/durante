"""Replay the two exploratory lookup policies on the existing neighbor and grid recordings."""
from dataclasses import replace
import json
from types import SimpleNamespace

from . import (trial_counters, trial_links_results, trial_tested_pairs as previous)
from collect import require


PIN = "54050dfae92ed7e7a330ade40acfb3df125ecd6a6928b559934a179203a21bc2"
CANDIDATES = {
    "page": "a3a836cb457400d4bcf5fddffde93a9a95432abf39d91fa7356ae58f4e9ba788",
    "line": "548b754e445b8d075018a88f5ea1f20ab09b581c76be4358a010cb4f947e3b0d",
}


def comparison(name, captures):
    clients = dict(base=previous.CLIENTS["plus"], plus=CANDIDATES[name])
    panel = replace(previous.PANELS[previous.NEW], clients=clients)
    require(isinstance(captures, list) and len(captures) == len(panel.cpus),
            "missing lookup comparison CPU")
    runs = dict(zip(panel.cpus, captures, strict=True))
    return SimpleNamespace(CLIENTS=clients, PANELS={previous.NEW: panel}, cases=previous.cases,
                           read=lambda key, cpu: runs[cpu])


def score():
    archive = trial_counters.pinned("gather-pilots.json.gz", PIN)
    require(archive.keys() == CANDIDATES.keys(), "different lookup policies")
    studies = {name: trial_links_results.score(source=comparison(name, archive[name]))
               for name in CANDIDATES}
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, development_only=True,
                studies=studies)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
