"""Score checked accesses on twelve development problems and two held-out problems."""
import json

from . import (trial_depot_recordings, trial_depot_windows, trial_ready_results as ready,
               trial_stride_pairs as clients, trial_terminal_results as previous)
from collect import require


WINDOWS = (*previous.WINDOWS, (trial_depot_windows, trial_depot_recordings.read))


def recordings(source=clients, *, new_only=False):
    require(source.CLIENTS == clients.CLIENTS and tuple(source.PANELS) == tuple(clients.REGISTRATIONS)
            and source.PANELS == clients.PANELS, "different stride comparison schedules")
    require(type(new_only) is bool, "invalid transfer selection")
    if new_only:
        meta, panels = ready.collect(source, {clients.NEW: clients.fresh}, WINDOWS[-1:])
    else:
        meta, panels = ready.collect(source, clients.REGISTRATIONS, WINDOWS)
    expected = (2, 64, 10_240) if new_only else (14, 448, 71_680)
    require((meta["problems"], meta["cases"], meta["unique_streams"]) == expected,
            "different stride comparison coverage")
    return meta, panels


def score():
    return previous.evaluate(clients, *recordings(), plan=clients)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
