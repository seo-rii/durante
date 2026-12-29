"""Score checked accesses on twelve development problems and two held-out problems."""
import json

from . import (trial_depot_recordings, trial_depot_windows, trial_ready_results as ready,
               trial_stride_pairs as clients, trial_terminal_results as previous)
from collect import require


WINDOWS = (*previous.WINDOWS, (trial_depot_windows, trial_depot_recordings.read))


def recordings(source=clients):
    require(source.CLIENTS == clients.CLIENTS and tuple(source.PANELS) == tuple(clients.REGISTRATIONS)
            and source.PANELS == clients.PANELS, "different stride comparison schedules")
    meta, panels = ready.collect(source, clients.REGISTRATIONS, WINDOWS)
    require((meta["problems"], meta["cases"], meta["unique_streams"]) == (14, 448, 71_680),
            "different stride comparison coverage")
    return meta, panels


def score():
    return previous.evaluate(clients, *recordings(), plan=clients)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
