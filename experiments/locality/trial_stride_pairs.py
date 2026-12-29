"""Compare checked access with byte and element cursors on fixed and fresh inputs."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_depot_zone as fresh, trial_entry as entry,
               trial_feedback, trial_ready_clients, trial_terminal_pairs as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="749a740abc9df3edc5ed89624f13e0cf87eb6f7c09235725321a8bc894fa1bcb")
DEVELOPMENT = tuple(previous.PANELS)
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in previous.PANELS.items()}
PANELS[NEW] = replace(PANELS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)
PINS = {
    "links-grid": {
        4: "b4aca91f0ec863c0263bddef4e3b83d7fcc6538b55b4b96088e2c7ffd76d86c8",
        6: "b5111a7f13faa36f96107d0fef2236ff80e5b8780caeea7867264e574b799882",
    },
    "routing-sum": {
        4: "2e22077e988072bf8edf6ef5295c281233438c6a4a3b60abac7fa07db96dc404",
        6: "7132e1dd5215146d25b78f5965e00cbaf793503a04c951a6ce225868c357a3fc",
    },
    "owner-span": {
        4: "b8f5fc6c11abffc8028e26b865711df3f66d13c81adb44cf855199e70be3b15e",
        6: "01b9f4f166e0e25ce78908536e67991d05add4b7b7977f9ab835c359b8c30800",
    },
    "ids-steps": {
        4: "2f3f3774360ba9854b9e073335ba512a5af4e0533453b5b09a47de251e75af7f",
        6: "4a3f7505a09cc6eee47a03ffd9a34ae3bade3a2cf0588bf9883b475c4c4ba8e5",
    },
    "join-pairs": {
        4: "c33f1178430c38eb756ece2a085c14b107f0580e9ef319db0208164c2845ae31",
        6: "894497efbc0c54644e7c13370eaee4fd9aa1dfb4c55a00b2792bbae64454a02a",
    },
    "price-flow": {
        4: "369ce78f59e01a68506b17c250565f3844ad50cf543e5be0b073687406f493a7",
        6: "3be77d4ea0dd52be7f9c6c98ac3c7dff61a5396ce26d89c3395d905d7235cd1f",
    },
    "depot-zone": {
        4: "dafa93bd7eeb2228d607e62edaf3f40ba291dc4f7c57b9844bf7ca0bfe82364a",
        6: "aae67b851e7877007f4912c864b0866b274cd3f86d4bdd07dce0f391cfee4275",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered stride recording")
    return trial_feedback.read(key, cpu, archive="stride-access", pins=PINS, panels=PANELS)


def cases(key):
    require(key in REGISTRATIONS, "unregistered stride comparison")
    return REGISTRATIONS[key].cases()


def registrations():
    return trial_ready_clients.verify_plan(PANELS, REGISTRATIONS, CLIENTS)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], registrations, register=True, cohorts=PANELS)
