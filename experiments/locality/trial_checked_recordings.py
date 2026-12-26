"""Native recordings at the preselected intermediate limits for membership queries and two-step distances."""
from . import trial_counters
from collect import require


PINS = {
    "original": {
        0: "ec53ab558168e19d34f6cbffcc05e92a2167136c887925f694ad3f76fc4b9930",
        2: "a5ae52b46684f4b64c6307c309e27ecb8c240b7a434c6b7909e1a44727e22710",
    },
    "repeat": {
        0: "f9d104245372f39ba7511c7357b13131e34a81f9f6910631f26494521fff1bcb",
        2: "e214c34dd5709b04f73fd90b0bab925629f870645b1230a4b66078c8fa602032",
    },
}


def read(phase, cpu):
    require(phase in PINS and type(cpu) is int and cpu in PINS[phase], "unregistered checked lookup window recording")
    prefix = "checked-windows" if phase == "original" else "checked-windows-repeat"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[phase][cpu])
