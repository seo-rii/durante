"""Test the checked remap client on both worker populations and a new sequential control."""
from dataclasses import replace
from functools import partial

from . import (trial_access_pilots as pilots, trial_change_panel as changes, trial_entry as entry,
               trial_feedback, trial_ready_clients, trial_remap_pairs as previous,
               trial_stamp_queue as fresh, trial_uniform_pairs as common)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus=pilots.GUARD)
HISTORY = previous.HISTORY
DEVELOPMENT = previous.READY
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
READY = tuple(REGISTRATIONS)
TARGETS = dict(previous.TARGETS)
TARGETS[NEW] = replace(TARGETS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                       registration=fresh.DIRECT)
PANELS = {k: replace(p, clients=CLIENTS) for k, p in previous.PANELS.items()}
PANELS[NEW] = replace(TARGETS[NEW], clients=CLIENTS)
PINS = {}


def cases(key):
    require(key in PANELS, "unregistered checked remap schedule")
    return fresh.cases() if key == NEW else previous.cases(key)


def read(key, cpu):
    require(key in PINS, "unregistered checked remap recording")
    return trial_feedback.read(key, cpu, archive="guard", pins=PINS, panels=PANELS)


def registrations():
    require(CLIENTS == pilots.PILOTS["guard"][2] and CLIENTS["base"] == previous.CLIENTS["plus"]
            and tuple(PANELS) == HISTORY + READY and tuple(TARGETS) == READY == (*DEVELOPMENT, NEW),
            "different checked remap pair or schedules")
    trial_ready_clients.verify_plan({k: PANELS[k] for k in READY}, REGISTRATIONS, CLIENTS)
    fresh.registrations()
    return common.verify(PANELS, CLIENTS, previous.historical.PANELS, TARGETS, cases)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
