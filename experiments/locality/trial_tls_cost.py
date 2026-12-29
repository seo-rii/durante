"""Measure shorter TLS callback argument stores against an unchanged byte cursor client."""
import json

from . import trial_counters, trial_entry_cost as cost, trial_stride_pairs as study


ARCHIVE = "tls-offset-cost.json.gz"
PIN = "2fa5b5794a035369fc235010aaa9403fa644abf95d32858a280ab5a0e0fcd253"
CLIENTS = dict(base=study.CLIENTS["plus"], plus="93e1ec5a93d8a997d889e0ce729a8f82685a15fd399228ed01e3a7b3f8e78f82")
CPUS = (1, 3)
GROUPS = ("price-flow", "depot-zone")


def score():
    data = trial_counters.pinned(ARCHIVE, PIN)
    runs = cost.checked_groups(data, study, GROUPS, CLIENTS, CPUS)
    return cost.grouped_report(runs, study, GROUPS, CLIENTS, CPUS)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
