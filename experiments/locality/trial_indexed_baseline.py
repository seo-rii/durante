"""Measure the full indexed client directly against the installed v15r1 library."""
from dataclasses import replace

from . import (default_model as model, trial_entry as entry, trial_feedback, trial_indexed_pairs,
               trial_saved_update as saved)
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=trial_indexed_pairs.CLIENTS["plus"])
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(0, 2)) for key, panel in saved.PANELS.items()}
PINS = {
    "paired": {
        0: "2ad8cdf6c9f6e874aafdb5ba2a97ef0ee403fa67921574a7a86bf689b99dad0e",
        2: "4446872a7cc044bfad6b86da365fef330eccce78d4488e060d3ecb9827afc347",
    },
    "branches": {
        0: "3004290596d2c91af3e0f86af75a5bf073ce0a52d810e7dab0f20fffeba9024d",
        2: "bec4648dda1fe28e99f4862aaed8444e49fb2cb56889a2dbce3b5869f4e3817c",
    },
    "xornearest": {
        0: "f99f4317bf0d6d60399d7a5f82430af322e26c5911a46b2a3494dd165288907c",
        2: "37bf8c780ef01c9888fed30feedff7d6b4ffde4f43e91d524bd22002a3d01328",
    },
    "changes": {
        0: "c2ae4ec987ca3e9df70ece69b2e835bc5dbe9a20f3703706ba44051500257a92",
        2: "e9656b88fc0af3f69d90d11b41f9cddd287a52541cc4f7588709b34e3cda926a",
    },
    "keyslots": {
        0: "fac45f75bd5f69a12ecec4d2c43a23669338f00441bc230dfba2d4d392f95634",
        2: "983200aa4d4e7a40d326239ab6f1c0c8af33269f19497e5f2d358b6033fc5be6",
    },
    "updates": {
        0: "0c81c16e32614f1b33d28a8f5f9eb3f5d17aefad6253705dcc0469dd0269ff43",
        2: "587e5459f72179ce79d8c8c82a7ab12995e517f2fdd092097e459315512b96e7",
    },
    "operands": {
        0: "20d8a8ac222a78c470d2c173f805aa6c70886663878ff0ad62a68a94883b2e40",
        2: "be160f21b3ded3d0b3cc960040109d1efeb9c6bf134fc472745a5bd9eb4b8dd1",
    },
    "compute": {
        0: "b1f0c3c4efa6b797a904a882052e45e76dbd187edff369e5954328eca4d7fe89",
        2: "19a8827337286bbc67b3199152a2d47761b2c9d7f6b4c20c8ff1c1684134225c",
    },
    "reuse": {
        0: "65001fc5312be307c2833802a64afa99b155ea9b54b24a28ed008edaeeb7f6ae",
        2: "fd1964ea3699bbcdd2fe458f0ffb3983ca2bd5b9eab1f6ed8aed13eb471cffa0",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered installed comparison")
    return trial_feedback.read(key, cpu, archive="indexed-baseline", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered installed comparison")
    return saved.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], saved.registrations, cohorts=PANELS)
