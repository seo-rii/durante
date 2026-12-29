"""Measure the byte cursor change on all inputs from the original worker schedules."""
from dataclasses import replace

from . import (default_model as model, trial_change_panel as changes, trial_entry as entry, trial_feedback,
               trial_saved_update as historical, trial_stride_pairs as recent)
from collect import require


CLIENTS = recent.CLIENTS
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(4, 6)) for key, panel in historical.PANELS.items()}
PINS = {}


def cases(key):
    require(key in PANELS, "unregistered historical stride schedule")
    return historical.cases(key)


def read(key, cpu):
    require(key in PINS, "unregistered historical stride recording")
    return trial_feedback.read(key, cpu, archive="stride-history", pins=PINS, panels=PANELS)


def registrations():
    """Keep every old input, including cases without verdicts or matched native controls."""
    require(tuple(PANELS) == tuple(historical.PANELS) and CLIENTS == recent.CLIENTS,
            "different historical stride schedules or clients")
    previous, current = [], []
    launches = 0
    for key, original in historical.PANELS.items():
        panel, specs = PANELS[key], cases(key)
        require(panel == replace(original, clients=CLIENTS, cpus=(4, 6))
                and panel.registration == model.fingerprint(specs), "different historical stride plan")
        launches += 2 * len(specs) * (4 + 2 * panel.native_each_side)
        previous.extend(specs)
    recent.registrations()
    for key in recent.PANELS:
        current.extend(recent.cases(key))
    changes.distinct(current, previous)
    problems = {row["name"].split("/", 1)[0] for row in previous}
    require(len({row["name"] for row in previous}) == len(previous)
            and problems.isdisjoint(row["name"].split("/", 1)[0] for row in current),
            "overlapping historical stride problems or cases")
    return dict(clients=CLIENTS, cpus=(4, 6), schedules=tuple(PANELS), cases=len(previous),
                problems=len(problems), binaries=len({r["binary"] for r in previous}), launches=launches)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
