"""Compare a sequential index stream with and without observing the lookup it feeds."""
from . import (trial_entry as entry, trial_feedback, trial_routing_sum as fresh, trial_tested_pairs as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="f44e1af621cb3f1f034af423dad899747f6d5998bd901adc026670c0d5a8131b")
PANELS = previous.extend(previous.PANELS, CLIENTS, fresh)
NEW = fresh.GROUPS[1]
PINS = {
    previous.NEW: {
        1: "14279a756850f7daa6cb5261d513793d94dc27a474bf7ac69bd322520678ab4f",
        3: "9b7eb9bb9303acd6937b79af07b027ac6d119a946d4d9fc4d5c5e6afb65ddc75",
    },
    NEW: {
        1: "366e4b1c9aef2b9128e15b11d6c17d349d58ce0961214955d3abfff4845801a0",
        3: "5aded8de7a9bb61143ad56cd4725eaf71129b1f67da03d2576de70f8415003b6",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered table lookup comparison")
    return trial_feedback.read(key, cpu, archive="gather-store", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered table lookup inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
