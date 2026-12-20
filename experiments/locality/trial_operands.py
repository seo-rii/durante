"""Measure the same motion check with and without integer memory operands."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_final_rows as earlier,
               trial_keyslots as slots, trial_update_pairs as previous, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=previous.MOTION, plus="6506c9eeec0dc9aa626a9ec7206004023bc8313b9b905852335837b80f1024df")
PANELS = {k: replace(previous.PANELS[k], clients=CLIENTS) for k in (*previous.KNOWN, "updates")}
PANELS["keyslots"] = replace(slots.PANEL, clients=CLIENTS)
PANELS["operands"] = replace(PANELS["updates"], prepare=partial(changes.prepare, batch=worker.OPERAND_SET),
                             registration="a3b978e87029a75a79c3d92df6c1540bc520210af90301f8397c3da70eca1147")


def cases(key):
    require(key in PANELS, "unknown operand study")
    if key == "operands":
        return changes.worker_cases(key, PANELS[key].registration)
    if key == "keyslots":
        return slots.cases()
    return previous.cases(key)


def registrations():
    old = [s for k in earlier.PANELS for s in earlier.cases(k)]
    for key in ("xornearest", "changes", "keyslots", "updates"):
        old.extend(cases(key))
    return changes.distinct(cases("operands"), old)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["operands"], registrations, register=True, cohorts=PANELS)
