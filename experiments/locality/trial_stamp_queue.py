"""Register sequential and permuted lookups and queue peaks before measuring them."""
import json

from . import (queuepeak, stampmap, trial_badge_aisle, trial_change_panel as changes,
               trial_depot_zone, trial_limits as limits)


GROUPS = ("stamp-queue-native", "stamp-queue")
BATCH = limits.Batch("stamp-queue", (stampmap, queuepeak),
                     {"stampmap": stampmap.STUDY, "queuepeak": queuepeak.STUDY},
                     "0448006a1d628c8b71d1ca4e97f1bcdedb9b1f802eaaa016793cf5bd0ae7ab37", {})
DIRECT = "d06ffee9cb759e8467b61d44e88326518029498e636d90578b1e075ca8549695"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def registrations():
    earlier = trial_depot_zone.earlier_cases() + trial_depot_zone.cases() + trial_badge_aisle.cases()
    return changes.distinct(cases(), earlier)


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
