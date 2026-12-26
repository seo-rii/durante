"""Compare the saved-register client with paired loads feeding a test for zero."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback,
               trial_links_grid as fresh, trial_saved_update as previous)
from collect import require


def extend(panels, clients, study):
    """Keep each earlier schedule and add the new inputs with the same alternating controls."""
    key = study.GROUPS[1]
    require(key not in panels, "repeated comparison group")
    result = {name: replace(panel, clients=clients) for name, panel in panels.items()}
    result[key] = replace(result["reuse"], prepare=partial(changes.prepare, batch=study.BATCH),
                          registration=study.DIRECT)
    return result


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="285aeead239b42d2c4b414be893deb0604cc47ecedab440c3b806be8c5782e66")
PANELS = extend(previous.PANELS, CLIENTS, fresh)
NEW = fresh.GROUPS[1]
PINS = {
    NEW: {
        1: "52f00a71672f4703fa894b74702265ca0e852ea593d38b817987c7ce2da12df3",
        3: "4a68ca87a1e5b2ee9a6c6b17cb602037055b5ab27f73d484e6564bdecd2f1dbb",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered tested pair comparison")
    return trial_feedback.read(key, cpu, archive="tested-loads", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered tested pair inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
