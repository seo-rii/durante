"""Register intermediate deadlines before measuring batched membership queries and two-step distances."""
from . import default_model as model, trial_ids_steps, trial_ready_windows as windows


BATCHES = (trial_ids_steps.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "checked-windows-requests.json.gz"
REQUESTS_SHA256 = "608814e5336b1e6dfb9c8a3ebec204d25c9a5192a8b4f0869c88dbd40a8afa08"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
