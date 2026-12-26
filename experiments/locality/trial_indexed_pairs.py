"""Follow scaled element indices into dependent table reads on three fixed schedules."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_gather_pairs as previous,
               trial_owner_span as fresh, trial_tested_pairs)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="8699612976a4d38bb45603acda8e73bb0baff24f1728f9ea5348a2a3e26eb4c5")
DEVELOPMENT = (trial_tested_pairs.NEW, previous.NEW)
NEW = fresh.GROUPS[1]
PANELS = {key: replace(previous.PANELS[key], clients=CLIENTS, cpus=(0, 2)) for key in DEVELOPMENT}
PANELS[NEW] = replace(PANELS[previous.NEW], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)


def cases(key):
    require(key in PANELS, "unregistered scaled index inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
