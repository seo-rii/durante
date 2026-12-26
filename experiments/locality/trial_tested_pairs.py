"""Compare the saved-register client with paired loads feeding a test for zero."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback,
               trial_links_grid as fresh, trial_saved_update as previous)
from collect import require


def extend(panels, clients, study):
    """Keep each earlier schedule and add the new inputs with the same alternating controls."""
    key = study.GROUPS[1]
    require(key not in panels, "repeated comparison group")
    result = {name: replace(panel, clients=clients) for name, panel in panels.items()}
    result[key] = replace(result["reuse"], prepare=partial(changes.prepare, batch=study.BATCH),
                          registration=study.DIRECT)
    return result


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="285aeead239b42d2c4b414be893deb0604cc47ecedab440c3b806be8c5782e66")
PANELS = extend(previous.PANELS, CLIENTS, fresh)
NEW = fresh.GROUPS[1]
PINS = {
    "paired": {
        1: "601223f5afb8a74f7a36782aac54e8c4c91cab5e843e2a198f705b4093215973",
        3: "01e4e39c80a2e56c6618423a58123c69288b7eba1224918f1a71bc9c50eba84b",
    },
    "branches": {
        1: "c6f91ae6e6dad50a601b9357ee083a98700333553661e965cee3901921b3d3bc",
        3: "385e2e5c3d54510be7eaf921f6b3e1687f9081d160375577128919478a7ad9c7",
    },
    "xornearest": {
        1: "40de5a198fd869dd52b229e7bc85529d753b6c8ca06ca639fa188bb819ec859c",
        3: "2f983f9c3ce4b47e9b18f3bd492b5a3de94cbca0c11e94a166210bf7e4966fcf",
    },
    "changes": {
        1: "70d4e207d62995583e776d7c523bc66543cf702ed45f5cd7253826a089888d0b",
        3: "1ae17d7f12fc97ac6c94db02db1487d3452d98309079101f8d02e4c652b0581e",
    },
    "keyslots": {
        1: "d5297093739c464fc338b20a9303e74809d01d40ca5f4ca8be2e3a238a29c8f2",
        3: "f3ff3c8f6efde57ddbc5b16b713a61369d3fe7ccd79eab275926d8a04ddb005a",
    },
    "updates": {
        1: "a21efaab33b9f8c949c4033f707647831afb6d86b5ab205c9d002de7f46d5c1c",
        3: "0c684c5c303510d6fcf6f335707c02088b951c1a1ee44237a3d7988af7ed08a7",
    },
    "operands": {
        1: "6ee0a85c0d92e721ecc2007634b571917389dd4ab87072cbfce9bd965be19a20",
        3: "7b8479f30b30dbb2397d2719f66f213854139772dafe493ea6323707c9b14b7b",
    },
    "compute": {
        1: "ef53ab0fad483b31cf27b7e12c8371004fe2a808978fda3a99e68aefeb17d0d2",
        3: "0434abe5e85752d3442166c1ab1a4a8f3aaa94b542d1f9f308903ac645657885",
    },
    "reuse": {
        1: "d3fbc91b2dcf666ff8c8f74c90207fed5b69059848060030e574f44ad2387307",
        3: "7ed5ab4534d97a23c1aa472a343a0638ce0e05d579a40fcea535e73a03672710",
    },
    NEW: {
        1: "52f00a71672f4703fa894b74702265ca0e852ea593d38b817987c7ce2da12df3",
        3: "4a68ca87a1e5b2ee9a6c6b17cb602037055b5ab27f73d484e6564bdecd2f1dbb",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered tested pair comparison")
    return trial_feedback.read(key, cpu, archive="tested-loads", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered tested pair inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
