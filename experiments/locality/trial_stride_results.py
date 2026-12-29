"""Score byte cursor tracking separately on the original and target-ready workers."""
import argparse
import json

from . import (trial_depot_recordings, trial_depot_windows, trial_native_cost, trial_ready_results as ready,
               trial_saved_score, trial_stride_history, trial_stride_pairs as clients,
               trial_terminal_results as previous)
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    historical = parser.add_mutually_exclusive_group()
    historical.add_argument("--history", action="store_true", help="replay all 75 earlier worker problems")
    historical.add_argument("--history-cost", action="store_true", help="check matched historical native costs")
    args = parser.parse_args(argv)
    if args.history or args.history_cost:
        trial_stride_history.registrations()
        result = (trial_saved_score.score(source=trial_stride_history) if args.history
                  else trial_native_cost.score(trial_stride_history))
    else:
        result = score()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
