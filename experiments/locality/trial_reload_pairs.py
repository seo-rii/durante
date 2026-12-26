"""Compare guarded lookups with and without support for reloading array bases from the stack."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_checked_pairs as previous, trial_entry as entry,
               trial_feedback, trial_join_pairs as fresh)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="43c31c30e4ae00c799581290abab07168a1e123ae6e776570db2bf9e0982b82e")
DEVELOPMENT = previous.NEW
NEW = fresh.GROUPS[1]
PANELS = {DEVELOPMENT: replace(previous.PANELS[DEVELOPMENT], clients=CLIENTS)}
PANELS[NEW] = replace(PANELS[DEVELOPMENT], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)
PINS = {
    NEW: {
        4: "807c50514e56ce6f329d5221f184a22e72b4e7d0f795c6f267df0d94af854c64",
        6: "603437f272391c7f999ab430555844c7982d0f85b08c3a730f91bc48ea473642",
    },
    DEVELOPMENT: {
        4: "ee691b6ef58eef13c87d7b8088f9276dd9d37aec4d98e01eccb935518b2bd87a",
        6: "72da53486909721b168e163a3cf58f8a73c400d6a8e7c8127f7d1b5378cc7786",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered stack reload comparison")
    return trial_feedback.read(key, cpu, archive="reload-gather", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered stack reload inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
