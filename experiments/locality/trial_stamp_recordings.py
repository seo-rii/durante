"""Read both native rounds at intermediate limits for checksums and queue peaks."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "ff937b210c7449a5745432c98072c66abee7161968efe4a88ba1c261738de265",
        2: "58bc34ac105371254b865148d0dcfe75cb5bd9b38150f03c81f5e9ed64115529",
    },
    "repeat": {
        0: "2c1d1fbd8fcf22cdd8320214b48da5caf5e24f25b36c819115ddac301231407e",
        2: "c4a4ce66a9f5541592ce70431887688aba3a60ede465a37dba1dbe992b6650da",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered stamp window recording")
    prefix = "stamp-windows" if phase == "original" else "stamp-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
