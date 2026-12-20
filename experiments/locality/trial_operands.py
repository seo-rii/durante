"""Measure the same motion check with and without integer memory operands."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_final_rows as earlier,
               trial_keyslots as slots, trial_update_pairs as previous, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=previous.MOTION, plus="6506c9eeec0dc9aa626a9ec7206004023bc8313b9b905852335837b80f1024df")
PANELS = {k: replace(previous.PANELS[k], clients=CLIENTS) for k in (*previous.KNOWN, "updates")}
PANELS["keyslots"] = replace(slots.PANEL, clients=CLIENTS)
PANELS["operands"] = replace(PANELS["updates"], prepare=partial(changes.prepare, batch=worker.OPERAND_SET),
                             registration="a3b978e87029a75a79c3d92df6c1540bc520210af90301f8397c3da70eca1147")
PINS = {
    "keyslots": {
        1: "2672cedf0569c037f5a438da501bb3d2f38fb31cc9c635bdc71692156fc0fed8",
        3: "6423acf5b905eba68b23ee297cfda52b4335fba21e1b6a27f3a33c4ee7364a10",
    },
    "updates": {
        1: "1d2b448c217bf0fd1af4d4176d556237aadb263f228c6859e18f1958367a07f9",
        3: "099aa3ea1af90cb99eb11695198d771fee2125ace9c5de2d452785fcf71c806a",
    },
    "operands": {
        1: "55459ec77e4a1e2afeff7463b96e593a888e8a49e2d99e78f70b095459e5edc9",
        3: "11479d9c1da42cc1aad936135ec7b41c8eae96a37ede227f6435644cacadc3ca",
    },
}


def read(key, cpu):
    require(key in PINS, "missing operand capture")
    return trial_feedback.read(key, cpu, archive="integer-pairs", pins=PINS, panels=PANELS)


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
