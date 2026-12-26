"""Follow scaled element indices into dependent table reads on three fixed schedules."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_gather_pairs as previous,
               trial_owner_span as fresh, trial_tested_pairs)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="8699612976a4d38bb45603acda8e73bb0baff24f1728f9ea5348a2a3e26eb4c5")
DEVELOPMENT = (trial_tested_pairs.NEW, previous.NEW)
NEW = fresh.GROUPS[1]
PANELS = {key: replace(previous.PANELS[key], clients=CLIENTS, cpus=(0, 2)) for key in DEVELOPMENT}
PANELS[NEW] = replace(PANELS[previous.NEW], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)
PINS = {
    "links-grid": {
        0: "e40688e64cda3941345ee4681b9f788fc4875ca7c22bd0dddefcb8bbd1b862fe",
        2: "adc8d0ba505b1116579c5494facb007e8541ce150280781567ba301ac9c238f3",
    },
    "routing-sum": {
        0: "1af2390651b87a39adf0987700f336bb17f3e1588a2bbbb2765a85f963afbf89",
        2: "3e40f8be2d1867c716c46e577a395c41627c7443f15719ba229b00c67368b87f",
    },
    NEW: {
        0: "77c6f0ddd942f55a445fdaaed62be97f6096165572ee90b33a363c0f243d0263",
        2: "e5abc8d99780f4ed73e22773adbc966387db807799d681897d9620833856dcc5",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered scaled index comparison")
    return trial_feedback.read(key, cpu, archive="indexed-stream", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered scaled index inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
