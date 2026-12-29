"""Register intermediate deadlines for badge expiry and aisle runs."""
from . import default_model as model, trial_badge_aisle, trial_ready_windows as windows


BATCHES = (trial_badge_aisle.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "badge-windows-requests.json.gz"
REQUESTS_SHA256 = "727e8d3341be23418574f9a4490b996fde5206239fecc2c9305aa4cddbe64c78"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
