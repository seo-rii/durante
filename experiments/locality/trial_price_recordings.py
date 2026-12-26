"""Native recordings at the preselected intermediate limits for retail charges and shipment balances."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "9fe92cdd6bb5e2715b5e0e85f51e5ab137c34942433110d515b81c5cef4a59c8",
        2: "96d315b152fe8227129b404fa70e32cad7519070323f90b29f4dc880b6d960c3",
    },
    "repeat": {
        0: "c5e7ce7014da210da4898f3d4cf2cb77be6a640cbc5f5a0aaae63a1e6c029716",
        2: "c54ef659fd1f75689bcaa5d03f8de05c52c30ffc0ef1a75fd24e79666cb0c87c",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered price window recording")
    prefix = "price-windows" if phase == "original" else "price-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
