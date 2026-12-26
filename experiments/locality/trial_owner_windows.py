"""Register intermediate deadlines before measuring last events and shortest spans."""
from . import default_model as model, trial_owner_span, trial_ready_windows as windows


BATCHES = (trial_owner_span.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "owner-windows-requests.json.gz"
REQUESTS_SHA256 = "af2a86be915ba9a19609ecb4619bdeb7da7aeed4c5588436e7bb07b39bf1a754"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
