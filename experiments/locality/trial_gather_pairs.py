"""Compare a sequential index stream with and without observing the lookup it feeds."""
from . import (trial_entry as entry, trial_routing_sum as fresh, trial_tested_pairs as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="f44e1af621cb3f1f034af423dad899747f6d5998bd901adc026670c0d5a8131b")
PANELS = previous.extend(previous.PANELS, CLIENTS, fresh)
NEW = fresh.GROUPS[1]


def cases(key):
    require(key in PANELS, "unregistered table lookup inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
