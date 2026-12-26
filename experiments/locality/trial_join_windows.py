"""Register intermediate deadlines before measuring batch category matches and request pairs."""
from . import default_model as model, trial_join_pairs, trial_ready_windows as windows


BATCHES = (trial_join_pairs.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "join-windows-requests.json.gz"
REQUESTS_SHA256 = "48e58b7e8ea98ddba5e297a21ca6f8a017b05ec0a1f9f0876d3004b11a65a6fd"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
