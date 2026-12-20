"""Repeat the signed loop comparison with paired scalar update sampling."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_final_rows as earlier,
               trial_keyslots as slots, trial_v15r1 as worker, trial_xornearest as nearest)
from collect import require


ADDRESS = "c3939c625d21e15f0166146b497883b81bf8e7eb90756f74541989f23391e2cb"
MOTION = "95dd94838ca2ac4a50a2a5c8f93a23ac538bbd41674777610f75a8d0d337d712"
CLIENTS = dict(base=earlier.CLIENTS["plus"], plus=MOTION)
DEVELOPMENT = ("address", "motion")
KNOWN = ("paired", "branches", "xornearest", "changes")
PANELS = {
    key: replace(panel, clients=CLIENTS, cpus=(1, 3)) for key, panel in (
        ("paired", earlier.PANELS["paired"]), ("branches", earlier.PANELS["branches"]),
        ("xornearest", nearest.PANEL), ("changes", changes.PANEL),
    )
}
PANELS.update(
    address=replace(slots.PANEL, clients=dict(CLIENTS, plus=ADDRESS), cpus=(0, 2)),
    motion=replace(slots.PANEL, clients=CLIENTS, cpus=(0, 2)),
    updates=replace(changes.PANEL, clients=CLIENTS, cpus=(1, 3),
                    prepare=partial(changes.prepare, batch=worker.UPDATE_SET),
                    registration="3326f34552deed8f9b048da27a499e985b038047de2f548ad9c234c5c982243e"),
)


def cases(key):
    require(key in PANELS, "unknown update study")
    if key in DEVELOPMENT:
        return slots.cases()
    if key == "updates":
        return changes.worker_cases(key, PANELS[key].registration)
    if key == "changes":
        return changes.cases()
    if key == "xornearest":
        return nearest.cases(key)
    return earlier.cases(key)


def registrations():
    old = [s for k in earlier.PANELS for s in earlier.cases(k)]
    for k in ("xornearest", "changes", "motion"):
        old.extend(cases(k))
    return changes.distinct(cases("updates"), old)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["updates"], registrations, register=True, cohorts=PANELS)
