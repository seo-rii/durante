"""Register the intermediate limits for table checksums and queue peaks."""
from . import default_model as model, trial_ready_windows as windows, trial_stamp_queue


BATCHES = (trial_stamp_queue.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "stamp-windows-requests.json.gz"
REQUESTS_SHA256 = "7fdd7fd647800d8a16138aa33508b59bf8daf157c49ac6078a1b62a3b08aaa7d"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
