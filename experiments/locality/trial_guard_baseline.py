"""Compare the installed and checked remapping libraries through the same direct launcher."""
from dataclasses import replace

from . import (default_model as model, trial_entry as entry, trial_feedback, trial_guard_pairs as candidate,
               trial_uniform_pairs as common)
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=candidate.CLIENTS["plus"])
HISTORY = candidate.HISTORY
READY = candidate.READY
REGISTRATIONS = candidate.REGISTRATIONS
DEVELOPMENT = candidate.DEVELOPMENT
NEW = candidate.NEW
fresh = candidate.fresh
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in candidate.PANELS.items()}
PINS = {}


def cases(key):
    require(key in PANELS, "unregistered installed comparison")
    return candidate.cases(key)


def read(key, cpu):
    require(key in PINS, "unregistered installed comparison")
    return trial_feedback.read(key, cpu, archive="guard-baseline", pins=PINS, panels=PANELS)


def registrations():
    plan = candidate.registrations()
    require(CLIENTS == dict(base=model.R1_CLIENT, plus=plan["clients"]["plus"])
            and tuple(PANELS) == HISTORY + READY == plan["schedules"], "different installed comparison")
    result = common.verify(PANELS, CLIENTS, {k: candidate.PANELS[k] for k in HISTORY},
                           {k: candidate.PANELS[k] for k in READY}, cases)
    require(result == dict(plan, clients=CLIENTS), "different installed comparison coverage")
    return result


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
