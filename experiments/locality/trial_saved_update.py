"""Compare live address pairs with one saved component after a store."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_compute_pairs as previous, trial_entry as entry,
               trial_feedback, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="8b9f175d19bfcdee58f01142322e019583ce80ba358c7208483353fb9d829646")
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in previous.PANELS.items()}
PANELS["reuse"] = replace(PANELS["compute"], prepare=partial(changes.prepare, batch=worker.REUSE_SET),
                          registration="3b6130afa089154e026e30c071c98c9995d79a235f0dd30395ac0ebed320c16d")
PINS = {}


def read(key, cpu):
    require(key in PINS, "missing saved address comparison")
    return trial_feedback.read(key, cpu, archive="saved-update", pins=PINS, panels=PANELS)


def cases(key):
    if key == "reuse":
        return changes.worker_cases(key, PANELS[key].registration)
    return previous.cases(key)


def registrations():
    return changes.distinct(cases("reuse"), previous.earlier_cases() + previous.cases("compute"))


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["reuse"], registrations, register=True, cohorts=PANELS)
