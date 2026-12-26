"""Native recordings at the preselected intermediate limits for last events and shortest spans."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "6a7ff06112215b45da1286b31ddd99fdae067b6f94b8bf1f13ed0a0f50827846",
        2: "1c1177238091aa0c32e212373031f8a5dc5707b8b3b0a337204944c62f8b4d68",
    },
    "repeat": {
        0: "e5a0c3406cf8bb8fc879c222301c303775aa1c09c151426254748658297109e6",
        2: "dfb7b9eb3609ddd8a44ab385ccdf0613d9f33f5fd3ee42ca70bb63f11256c409",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered owner window recording")
    prefix = "owner-windows" if phase == "original" else "owner-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
