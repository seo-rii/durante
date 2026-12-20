"""Repeat the signed loop comparison with paired scalar update sampling."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_final_rows as earlier,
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
PINS = {
    "address": {
        0: "93736cc4febd3f9c2fc89c143425fd7c402cf6a0fd42850577409750c2eabcce",
        2: "46beab1c4c62c232de8e076df259d9e51ed9b83e7bed9cb9b0608de4450ccfaa",
    },
    "motion": {
        0: "5bdfa243a017cbc6bad4a6e1a2a8dbea6c6a174c157731a85dd3c98cfa90deb0",
        2: "3a184d6b85f445510faa50a95fec336dc1bbf9dc272bfcaccf766b92bc534953",
    },
    "updates": {
        1: "c8b079dce7a0aa6c48f675db64e28910292303bdd2ac4d89aab63bb22380a8df",
        3: "1c403bb9062b6a37de953716061939131498037dc58be27d302bef2aac201990",
    },
}


def read(key, cpu):
    require(key in PINS, "missing paired update capture")
    return trial_feedback.read(key, cpu, archive="scalar-pairs", pins=PINS, panels=PANELS)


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
