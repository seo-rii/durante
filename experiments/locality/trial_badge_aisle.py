"""Register badge expiry and aisle runs before measuring either program."""
import json

from . import aislerun, badgeexpiry, trial_change_panel as changes, trial_depot_zone, trial_limits as limits


GROUPS = ("badge-aisle-native", "badge-aisle")
BATCH = limits.Batch("badge-aisle", (badgeexpiry, aislerun),
                     {"badgeexpiry": badgeexpiry.STUDY, "aislerun": aislerun.STUDY},
                     "89174045d5c6899e44b47b792a61fe8d8b2c7952bdf401044313dc0bfa3e68da", {})
DIRECT = "383887c1bf21765e07735af8c32157d35b9c73b292593f5549998658cafddf1e"


def cases():
    return changes.direct_cases(limits.registered(BATCH), DIRECT)


def registrations():
    return changes.distinct(cases(), trial_depot_zone.earlier_cases() + trial_depot_zone.cases())


if __name__ == "__main__":
    print(json.dumps(registrations(), indent=2))
