"""Register retail pricing and transfer balances at the original deadlines."""
import json

from . import parcelnet, pricebook, trial_change_panel as changes, trial_join_pairs, trial_limits as limits


GROUPS = ("price-flow-native", "price-flow")
BATCH = limits.Batch("price-flow", (pricebook, parcelnet),
                     {"pricebook": pricebook.STUDY, "parcelnet": parcelnet.STUDY},
                     "0b6c58177fe1a6a1055fd80d808916aa2a481c7c9d1978bdb7308610230857e3", {})
DIRECT = "7801d183fb3980167e1f9b5619863b8d707ae96c078c7df246c3ad173d0031a6"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def earlier_cases():
    return trial_join_pairs.earlier_cases() + trial_join_pairs.cases()


def registrations():
    return changes.distinct(cases(), earlier_cases())


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
