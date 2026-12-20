"""Diagnose two previously examined problems with paired reads before a zero test."""
from dataclasses import replace
from types import SimpleNamespace

from . import (default_model as model, trial_candidate as candidate, trial_compute_repeat as repeat,
               trial_counters, trial_entry as entry, trial_saved_update as saved, trial_timeout_inputs,
               trial_update_score as updates, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=saved.CLIENTS["plus"], plus="8cb29dcc800d2f0b8247ca311eedc2912d0e15dde49d50beff7fc29edcd5aebb")
PANELS = {"reuse": replace(saved.PANELS["reuse"], cpus=(0, 2), clients=CLIENTS)}
PINS = {
    0: "22ab851545fbd384be649ca96339f9425e7161fc59fd20b6717bbe563c45a15a",
    2: "fc3f06b093fc4cbdfde0cc79fa233778019ab56104f266afcff67584cb768d26",
}


def cases(key):
    require(key in PANELS, "unregistered read comparison")
    return saved.cases(key)


def read(key, cpu):
    require(key in PANELS and type(cpu) is int and cpu in PANELS[key].cpus, "unregistered read comparison")
    return trial_counters.pinned(f"tested-pair-cpu{cpu}.json.gz", PINS[cpu])


def score():
    frozen = model.read_model()
    groups, cost, _ = candidate.acquire(frozen, [worker.REUSE], history=False)
    source = SimpleNamespace(CLIENTS=CLIENTS, PANELS=PANELS, cases=cases, read=read)
    sets, data, direct = updates.collect("reuse", groups, frozen, source=source)
    names = sets["reuse"]
    require(names == {s["name"] for s in cases("reuse")}, "unmatched read comparison")
    replay, inputs = trial_timeout_inputs.recheck(names, data, worker.REUSE, repeat.read_reuse)
    summary = updates.summarize(names, **data)
    for unit in ("input_limits", "submissions"):
        require(replay["results"]["original"][unit] == summary[unit], "different original votes")
    problems = {p: updates.summarize({n for n in names if n.startswith(p + "/")}, **data)
                for p in worker.REUSE_SET.studies}
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                installed=model.R1_CLIENT, server=worker.SERVER, worker_cpus=candidate.WORKER_CPUS,
                worker_receipts=cost["receipts"], native_launches=6 * len(data["votes"]),
                direct=direct, summary=summary, problems=problems, replay=replay, timeout_inputs=inputs)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["reuse"], score)
