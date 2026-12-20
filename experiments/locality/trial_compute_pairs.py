"""Compare the same paired updates with and without a coexisting compute charge."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_final_rows as earlier,
               trial_operands as previous, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="4babfdc040d0fcf642ac0cef2829540c68ac1bb9796f136d77e5109da2a350d3")
PANELS = {k: replace(panel, clients=CLIENTS) for k, panel in previous.PANELS.items()}
PANELS["compute"] = replace(PANELS["operands"], prepare=partial(changes.prepare, batch=worker.COMPUTE_SET),
                            registration="7a159e7a630451468386406be52f3f022c7309b1ee8e9a4465eba2302526c423")
PINS = {}


def read(key, cpu):
    require(key in PINS, "missing compute comparison")
    return trial_feedback.read(key, cpu, archive="compute-pairs", pins=PINS, panels=PANELS)


def cases(key):
    if key == "compute":
        return changes.worker_cases(key, PANELS[key].registration)
    return previous.cases(key)


def registrations():
    old = [s for k in earlier.PANELS for s in earlier.cases(k)]
    for key in ("xornearest", "changes", "keyslots", "updates", "operands"):
        old.extend(cases(key))
    return changes.distinct(cases("compute"), old)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["compute"], registrations, register=True, cohorts=PANELS)
