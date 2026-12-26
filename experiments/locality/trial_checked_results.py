"""Verify the guarded lookup on the development programs and the distinct registered pair."""
import argparse
import json

from . import (trial_checked_pairs as clients, trial_checked_windows, trial_ids_steps, trial_indexed_results,
               trial_owner_recordings, trial_owner_span, trial_owner_windows, trial_ready_window_results as windows)
from collect import require


REGISTRATIONS = {clients.DEVELOPMENT: trial_owner_span, clients.NEW: trial_ids_steps}


def recordings(key):
    require(key in REGISTRATIONS, "unregistered guarded lookup group")
    if key == clients.DEVELOPMENT:
        plan, reader = trial_owner_windows, trial_owner_recordings.read
    else:
        from . import trial_checked_recordings
        plan, reader = trial_checked_windows, trial_checked_recordings.read
    return windows.recordings(source=clients, registrations=(REGISTRATIONS[key],), plan=plan, reader=reader,
                              development_only=key == clients.DEVELOPMENT)


def score(key):
    meta, panels = recordings(key)
    return trial_indexed_results.compare(key, clients, REGISTRATIONS[key], meta, panels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=REGISTRATIONS)
    print(json.dumps(score(parser.parse_args().group), indent=2, allow_nan=False))
