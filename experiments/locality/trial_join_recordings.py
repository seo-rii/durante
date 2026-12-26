"""Native recordings at the preselected intermediate limits for batch joins and request pairs."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "d41eae53f4e853bdabed79714b518120b4f406039effdf505acaf2fe61401957",
        2: "d11f09e22a56b9d33f1923564a15f22f28a3d37d8e6b9ddec2593b8e8e01bef4",
    },
    "repeat": {
        0: "ac67acefd8b3c097952acdf05d88e94f87ad610ea74bd0a086accd65be1a0d9e",
        2: "6a867fc96cb26e551c2240e7812ff1ecab17b8d700d53462634053146671e10a",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered join window recording")
    prefix = "join-windows" if phase == "original" else "join-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
