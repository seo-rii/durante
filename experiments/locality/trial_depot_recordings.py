"""Read the two independent native rounds at intermediate limits for depot loads and zone crossings."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "c7d5c9919c9200ed0d937834dd8c414f0b7289100bca67f46e24655d32ffa611",
        2: "3f8273bfdfc721e2b2782acb55a90c7e553051d9476a9165e3fd6a19c8afc1bf",
    },
    "repeat": {
        0: "6c4cf6e5996613694a8e1b7f245bda42395a342588321c1961c4b9e2bbde13ba",
        2: "d20c6d001d62acaa126ae04cd07ced5f97daa4519779ebce8402517b26d1c404",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered depot window recording")
    prefix = "depot-windows" if phase == "original" else "depot-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
