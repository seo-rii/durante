"""Register deletion orders and square counts without reading timing results."""
import json

from . import (solidtiles, trial_change_panel as changes, trial_compute_pairs as earlier,
               trial_limits as limits, trial_saved_update as saved, unlinking)


GROUPS = ("links-grid-native", "links-grid")
BATCH = limits.Batch("links-grid", (unlinking, solidtiles),
                     {"unlinking": unlinking.STUDY, "solidtiles": solidtiles.STUDY},
                     "3cbfa13d6048e63cf131d8b6c70ef7f1e8943a5523c11266ecea090ce9e39006", {})
DIRECT = "7cfbebe484c5f51a14978c9ece55038fed0a66097f731059cb90f011b86217fd"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def registrations():
    old = earlier.earlier_cases() + saved.cases("compute") + saved.cases("reuse")
    return changes.distinct(cases(), old)


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
