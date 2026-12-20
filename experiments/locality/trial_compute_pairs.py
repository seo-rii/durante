"""Compare paired update sampling before and after admitting reads tagged with a compute cost."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_final_rows as earlier,
               trial_operands as previous, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="4babfdc040d0fcf642ac0cef2829540c68ac1bb9796f136d77e5109da2a350d3")
PANELS = {k: replace(panel, clients=CLIENTS) for k, panel in previous.PANELS.items()}
PANELS["compute"] = replace(PANELS["operands"], prepare=partial(changes.prepare, batch=worker.COMPUTE_SET),
                            registration="7a159e7a630451468386406be52f3f022c7309b1ee8e9a4465eba2302526c423")
PINS = {
    "paired": {
        1: "69e23fbf0a84a5ee0d013412982ff713ac36fa634090e0a19261240a240c0b03",
        3: "d5b69adaacd68166f9ff819a91804ef7d9ca0f8e1edd7bfdc31f0a6c4dd749a8",
    },
    "branches": {
        1: "51a813ae6329a7a8e7b96d417c8c9cdfe04618a29a1f40bd6e582c759ade02af",
        3: "df7aa336723552be92cc9178b8616652ccb23c4000ab8c18d16ed5c1b286eee5",
    },
    "xornearest": {
        1: "5e61bbeb98a95f6888451ed85c00e53ce55720ee9f3aaac5228c43f5259a107a",
        3: "9a78d06f3f919b7fd462fd1168d06e571cbf90d88a94a7e1b0a5f62a0fe9b1ff",
    },
    "changes": {
        1: "2be23623c69060213e1dd3465afac032b8700118104555111cf62ba30180f584",
        3: "3251f8c87fd0c17f3a2a63b8cdad961eb654da1088975955866fb1233f72bf12",
    },
    "keyslots": {
        1: "fa4cba80da153a6d8d3f8b1e46b3fe8be6fda6f6eb8dcf8c91fe860a646ae91c",
        3: "b61160dfb993471301b0aebda1ce1d746b18a9fa70a3faafb9168ef503fe1a03",
    },
    "updates": {
        1: "c06701143ebcfdf7c4a6226bdf181e0afdc81482cac9ba1acd50fb892a567138",
        3: "c8e48a406a8cfb4a56e3bb0c1a2d737bdc9bd874da840b27ad9849ea006b959c",
    },
    "operands": {
        1: "5f9dcdd7ce5b6f39b1a439e80947f1772d205ea99cc865f7110f0b953af45c8a",
        3: "98a0072596ad280f0a57fd703fa96186fd78f110c3b5b888d42fafeacdc4c6d9",
    },
    "compute": {
        1: "74c113c28310629e7da187051d2fde4b6bd903e26f6eb1b303820e80eb759bc1",
        3: "e9bc99374d3e6474887343ca92713b07fdffef44e044e52b99bf51c1e334c44b",
    },
}


def read(key, cpu):
    require(key in PINS, "missing compute comparison")
    return trial_feedback.read(key, cpu, archive="compute-pairs", pins=PINS, panels=PANELS)


def cases(key):
    if key == "compute":
        return changes.worker_cases(key, PANELS[key].registration)
    return previous.cases(key)


def earlier_cases():
    """All registered binaries and input streams preceding the compute trial."""
    old = [s for k in earlier.PANELS for s in earlier.cases(k)]
    for key in ("xornearest", "changes", "keyslots", "updates", "operands"):
        old.extend(cases(key))
    return old


def registrations():
    return changes.distinct(cases("compute"), earlier_cases())


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["compute"], registrations, register=True, cohorts=PANELS)
