"""Register intermediate deadlines before measuring retail charges and shipment balances."""
from . import default_model as model, trial_price_flow, trial_ready_windows as windows


BATCHES = (trial_price_flow.BATCH,)
DEADLINES = windows.DEADLINES
REGISTRATION = model.HERE / "price-windows-requests.json.gz"
REQUESTS_SHA256 = "973e72967e8d0f150ec5d8238b6b090b08e41bb3d6768016642f91ea0efca077"


def registered():
    return windows.load(BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    windows.run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)
