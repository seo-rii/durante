"""Compare the same two clients when a lookup selects another read or a counter update."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_price_flow as fresh,
               trial_ready_clients as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="9cf6f10e6fc99d0b1cd5456bce2802e2d38eab1944074ca4bcf61c154fc59d57")
DEVELOPMENT = tuple(previous.PANELS)
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in previous.PANELS.items()}
PANELS[NEW] = replace(PANELS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)


def cases(key):
    require(key in REGISTRATIONS, "unregistered dependent access comparison")
    return REGISTRATIONS[key].cases()


def registrations():
    return previous.verify_plan(PANELS, REGISTRATIONS, CLIENTS)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], registrations, register=True, cohorts=PANELS)
