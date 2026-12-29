"""Read both native rounds at intermediate limits for badge expiry and aisle runs."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "aa4582013dee3867ba1e3219a4cc0d036d1663547787d1cf591b4d6923f9fa5d",
        2: "2df650b647644edc2de042bea0bce049a7ca7a6c0e2fcd2e4bae2690d2fd13e0",
    },
    "repeat": {
        0: "6131fd6459220011e314294b781dc44c5d8f030d4ce1cce4c1bf225d0a7a87d6",
        2: "82904ede81e2c441932d3316cd6a6446ed416f3b26c433fae3118b035ece93f3",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered badge window recording")
    prefix = "badge-windows" if phase == "original" else "badge-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
