"""Use one pair of clients for all historical and target-ready inputs, including two fresh problems."""
from dataclasses import replace
from functools import partial

from . import (trial_access_pilots as pilots, trial_badge_aisle as fresh, trial_change_panel as changes,
               trial_entry as entry, trial_feedback, trial_ready_clients, trial_saved_update as historical,
               trial_stride_pairs as previous, trial_uniform_pairs as common)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus=pilots.REMAP)
HISTORY = tuple(historical.PANELS)
DEVELOPMENT = tuple(previous.PANELS)
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
READY = tuple(REGISTRATIONS)
TARGETS = dict(previous.PANELS)
TARGETS[NEW] = replace(TARGETS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                       registration=fresh.DIRECT)
PANELS = {k: replace(p, clients=CLIENTS, cpus=(4, 6)) for k, p in (historical.PANELS | TARGETS).items()}
PINS = {}


def cases(key):
    require(key in PANELS, "unregistered remapping schedule")
    return historical.cases(key) if key in HISTORY else REGISTRATIONS[key].cases()


def read(key, cpu):
    require(key in PINS, "unregistered remapping recording")
    return trial_feedback.read(key, cpu, archive="remap", pins=PINS, panels=PANELS)


def registrations():
    require(CLIENTS == dict(base=previous.CLIENTS["plus"], plus=pilots.REMAP)
            and tuple(PANELS) == HISTORY + READY and tuple(TARGETS) == READY == (*DEVELOPMENT, NEW),
            "different remapping client selection")
    trial_ready_clients.verify_plan({k: PANELS[k] for k in READY}, REGISTRATIONS, CLIENTS)
    fresh.registrations()
    return common.verify(PANELS, CLIENTS, historical.PANELS, TARGETS, cases)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
