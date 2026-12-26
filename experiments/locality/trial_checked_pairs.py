"""Compare charged and uncharged guarded lookups on two disjoint pairs of problems."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_ids_steps as fresh,
               trial_indexed_pairs as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="2b114a3730bbea82d44df83cafb3a4a2adabae2069f210c56f7590df8c48fcbb")
DEVELOPMENT = previous.NEW
NEW = fresh.GROUPS[1]
PANELS = {DEVELOPMENT: replace(previous.PANELS[DEVELOPMENT], clients=CLIENTS, cpus=(4, 6))}
PANELS[NEW] = replace(PANELS[DEVELOPMENT], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)
PINS = {
    NEW: {
        4: "4165a168876e8d1d7666b1d5b292448b03de689938df5997be7e019bc913ff30",
        6: "e889869bdff6d4fe1da91bc2a9c10bf0a47794fb5898948480c42c0d6f799a4d",
    },
    DEVELOPMENT: {
        4: "b326a40a7d60ba27c94babed37592efd94808ada2dbd05f880e49c38f7c2f2f3",
        6: "4e594d9e0f720071f3b2cf97b699e963af61df54280d0f2e6f94f803db4c2738",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered guarded lookup comparison")
    return trial_feedback.read(key, cpu, archive="checked-gather", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered guarded lookup inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
