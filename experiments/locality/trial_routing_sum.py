"""Register permutation placement and maximum subarray scans before measurement."""
import json

from . import (bestsum, rerouting, trial_change_panel as changes, trial_compute_pairs as earlier,
               trial_limits as limits, trial_links_grid, trial_saved_update as saved)


GROUPS = ("routing-sum-native", "routing-sum")
BATCH = limits.Batch("routing-sum", (rerouting, bestsum),
                     {"rerouting": rerouting.STUDY, "bestsum": bestsum.STUDY},
                     "2e84a96d09f38eaec881a169b1373c43f771b013062bfd49ab32db4397eea8e4", {})
DIRECT = "6761735c2e2e0831ca1d64f22f4397b20f943e7e3d6386dfb0190403c8fe1339"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def registrations():
    old = earlier.earlier_cases() + saved.cases("compute") + saved.cases("reuse") + trial_links_grid.cases()
    return changes.distinct(cases(), old)


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
