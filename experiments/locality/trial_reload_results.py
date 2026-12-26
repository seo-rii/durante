"""Check the same guarded client pair on the development inputs and the new join workloads."""
import argparse
import json

from . import (trial_checked_recordings, trial_checked_windows, trial_ids_steps, trial_indexed_results,
               trial_join_pairs, trial_join_recordings, trial_join_windows, trial_ready_window_results as windows,
               trial_reload_pairs as clients)
from collect import require


REGISTRATIONS = {clients.DEVELOPMENT: trial_ids_steps, clients.NEW: trial_join_pairs}


def recordings(key):
    require(key in REGISTRATIONS, "unregistered stack reload group")
    if key == clients.DEVELOPMENT:
        plan, reader = trial_checked_windows, trial_checked_recordings.read
    else:
        plan, reader = trial_join_windows, trial_join_recordings.read
    return windows.recordings(source=clients, registrations=(REGISTRATIONS[key],), plan=plan, reader=reader,
                              development_only=key == clients.DEVELOPMENT)


def score(key):
    meta, panels = recordings(key)
    return trial_indexed_results.compare(key, clients, REGISTRATIONS[key], meta, panels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=REGISTRATIONS)
    print(json.dumps(score(parser.parse_args().group), indent=2, allow_nan=False))
