"""Register last events per shared owner and shortest qualifying spans."""
import json

from . import (lastowner, shortspan, trial_change_panel as changes, trial_compute_pairs as earlier,
               trial_limits as limits, trial_links_grid, trial_routing_sum, trial_saved_update as saved)


GROUPS = ("owner-span-native", "owner-span")
BATCH = limits.Batch("owner-span", (lastowner, shortspan),
                     {"lastowner": lastowner.STUDY, "shortspan": shortspan.STUDY},
                     "a7b47c1d85cd95e284f3d0d693948b4fe55b421d87c50f00e34c7d180f6d1dbe", {})
DIRECT = "e8ccd34d240a1dded6f41e640790c236444ccf0b6a5c600687ff2be13915dbb5"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def registrations():
    old = (earlier.earlier_cases() + saved.cases("compute") + saved.cases("reuse")
           + trial_links_grid.cases() + trial_routing_sum.cases())
    return changes.distinct(cases(), old)


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
