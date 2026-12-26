"""Compare a sequential index stream with and without observing the lookup it feeds."""
from . import (trial_entry as entry, trial_feedback, trial_routing_sum as fresh, trial_tested_pairs as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="f44e1af621cb3f1f034af423dad899747f6d5998bd901adc026670c0d5a8131b")
PANELS = previous.extend(previous.PANELS, CLIENTS, fresh)
NEW = fresh.GROUPS[1]
PINS = {
    "paired": {
        1: "9596b04595e4c0ffeb902804bc4ecdb8f3a10932d916b66f0823ada18911eab6",
        3: "5085fcd8cbf2394d008952a81063f205a5b6d323ac237a362d17da8462389adc",
    },
    "branches": {
        1: "55d6cb78e218e992ac4f37fe5f463ab022572bdc317f1d794c191509f57eff92",
        3: "2bf78f1c4414535502d5bbf25b29e0a92a10cd4ad83ef876ce7c33727ac0226b",
    },
    "xornearest": {
        1: "f6744b1efcbb8b7aae081b8682161ac6ac48c91ac677a47f0e6e80a520d8cb1c",
        3: "03c405377d19e62d5a59c1c2a6f8ed733b22ef84902794db83e6fa82ce354a42",
    },
    "changes": {
        1: "c94c972eb8d190f3dd4d661bb52822b7ebd329e5fc340d05c46b4adbeee05fdf",
        3: "787fd5a25ea01216da6e79f3a60bea10650f11a37bfd1453f66320cbfe7e6f26",
    },
    "keyslots": {
        1: "ddd81e2401545fc69a5473530f380eb7ec92d96eaa7effe850a2e9de503276af",
        3: "4719a77cbd86482ed5762425355be38fb3675e3d0acd5dc847f7bcce7157870c",
    },
    "updates": {
        1: "b18c6aecf5482e4fa52bf6d7cc331e7b41f5f4a53fdf3a12c1b4fb714381d39e",
        3: "03c489e43e2a643bbed9520cb6c8ccdd944654b6a0ae1cd0d8a2b39e2054365d",
    },
    "operands": {
        1: "9231ef12403a666e93767ff053c50263a6b2e9d43acde6f924ecdeb08463c2de",
        3: "37a9b7f863a5ff18560ba9b7114f44cb9ddd52fc70e6cfd2e41758aa44c2ac18",
    },
    "compute": {
        1: "9f2b4259dcb7ed2a4e1de8d438107a2f913f07dec5c5946d40b17a322e515498",
        3: "e51fe1a89d6650091ba202eee0980c5e7b444d201887248a9af0e23b65a5bd8a",
    },
    "reuse": {
        1: "102c584f468868b9539b004f8baadd995fc1692e6aff210b634f0149367b70a9",
        3: "eb57e106cc401fc15e6002d1affebc14f7671b1da8bcb3cc50105e8032e6a27a",
    },
    previous.NEW: {
        1: "14279a756850f7daa6cb5261d513793d94dc27a474bf7ac69bd322520678ab4f",
        3: "9b7eb9bb9303acd6937b79af07b027ac6d119a946d4d9fc4d5c5e6afb65ddc75",
    },
    NEW: {
        1: "366e4b1c9aef2b9128e15b11d6c17d349d58ce0961214955d3abfff4845801a0",
        3: "5aded8de7a9bb61143ad56cd4725eaf71129b1f67da03d2576de70f8415003b6",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered table lookup comparison")
    return trial_feedback.read(key, cpu, archive="gather-store", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered table lookup inputs")
    return fresh.cases() if key == NEW else previous.cases(key)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], fresh.registrations, register=True, cohorts=PANELS)
