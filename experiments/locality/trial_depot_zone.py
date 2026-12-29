"""Register depot loads and zone crossings on the unchanged worker deadline grid."""
import json

from . import depotload, trial_change_panel as changes, trial_limits as limits, trial_price_flow, zonecut


GROUPS = ("depot-zone-native", "depot-zone")
BATCH = limits.Batch("depot-zone", (depotload, zonecut),
                     {"depotload": depotload.STUDY, "zonecut": zonecut.STUDY},
                     "049bd32ac9330b0ba877fc8c49eafb0337ff54d769ee43dfb24aa91715f033d1", {})
DIRECT = "ef80165af38badc2f5a5edd32778fbe0f14a7c5397a173f74c7d05a5ad173518"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def earlier_cases():
    return trial_price_flow.earlier_cases() + trial_price_flow.cases()


def registrations():
    return changes.distinct(cases(), earlier_cases())


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
