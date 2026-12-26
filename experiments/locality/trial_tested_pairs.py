"""Compare the saved-register client with paired loads feeding a test for zero."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_links_grid as fresh,
               trial_saved_update as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="285aeead239b42d2c4b414be893deb0604cc47ecedab440c3b806be8c5782e66")
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in previous.PANELS.items()}
NEW = fresh.GROUPS[1]
PANELS[NEW] = replace(PANELS["reuse"], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)


def cases(key):
    require(key in PANELS, "unregistered tested pair inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
