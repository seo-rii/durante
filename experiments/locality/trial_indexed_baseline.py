"""Measure the full indexed client directly against the installed v15r1 library."""
from dataclasses import replace

from . import default_model as model, trial_entry as entry, trial_indexed_pairs, trial_saved_update as saved
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=trial_indexed_pairs.CLIENTS["plus"])
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(0, 2)) for key, panel in saved.PANELS.items()}


def cases(key):
    require(key in PANELS, "unregistered installed comparison")
    return saved.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], saved.registrations, cohorts=PANELS)
