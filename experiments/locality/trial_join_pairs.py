"""Register category matches within batches and pairs of requests in the same bucket."""
import json

from . import batchjoin, bucketpairs, trial_change_panel as changes, trial_ids_steps, trial_limits as limits


GROUPS = ("join-pairs-native", "join-pairs")
BATCH = limits.Batch("join-pairs", (batchjoin, bucketpairs),
                     {"batchjoin": batchjoin.STUDY, "bucketpairs": bucketpairs.STUDY},
                     "f7f85d233689de770863421fcdba7529b785b0c8d17314ec44c39bc468282954", {})
DIRECT = "7f6105d36535b696a6bfe91a1d5c43ffe360232f55d93e5319f4340f672c1dcc"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def earlier_cases():
    return trial_ids_steps.earlier_cases() + trial_ids_steps.cases()


def registrations():
    return changes.distinct(cases(), earlier_cases())


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
