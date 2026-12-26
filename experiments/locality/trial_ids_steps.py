"""Register batched identity queries and two-step distances on functional graphs."""
import json

from . import (recentids, trial_change_panel as changes, trial_compute_pairs as earlier, trial_limits as limits,
               trial_links_grid, trial_owner_span, trial_routing_sum, trial_saved_update as saved, twostep)


GROUPS = ("ids-steps-native", "ids-steps")
BATCH = limits.Batch("ids-steps", (recentids, twostep),
                     {"recentids": recentids.STUDY, "twostep": twostep.STUDY},
                     "bebba0be96ca2986cdc8e4e2ddf376e7d8eb13b77dc2f71779e4e4d8cbfe5625", {})
DIRECT = "2bebb006172219605406670695d07d108e9e1c4a7521417e5f8cf6eb010454bb"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def earlier_cases():
    return (earlier.earlier_cases() + saved.cases("compute") + saved.cases("reuse")
            + trial_links_grid.cases() + trial_routing_sum.cases() + trial_owner_span.cases())


def registrations():
    return changes.distinct(cases(), earlier_cases())


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
