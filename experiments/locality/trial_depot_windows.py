"""Register intermediate deadlines for depot loads and zone crossings."""
from . import default_model as model, trial_depot_zone, trial_ready_windows as windows


BATCHES = (trial_depot_zone.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "depot-windows-requests.json.gz"
REQUESTS_SHA256 = "72ed52f20d467450ed3ea1befa29cc6ad13cc01f2b4a89e42eedcf2e9b6b730b"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
