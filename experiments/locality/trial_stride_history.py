"""Measure the byte cursor change on all inputs from the original worker schedules."""
from dataclasses import replace

from . import (default_model as model, trial_change_panel as changes, trial_entry as entry, trial_feedback,
               trial_saved_update as historical, trial_stride_pairs as recent)
from collect import require


CLIENTS = recent.CLIENTS
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(4, 6)) for key, panel in historical.PANELS.items()}
PINS = {
    "paired": {
        4: "e49a6ddb1d125dd1decd5f22b1e30119ddfe3800bcb385e30f57906ba0688a77",
        6: "a608d11fba052cf1748cb01b0e34f4374c336b7e0ba01841047441f9bc49cc9e",
    },
    "branches": {
        4: "319e9afc750ff29b046d861828b8649c3329da1bf1c663b56c4bfa6accfdcde9",
        6: "d5b2ee502cd60b5121a5de05bd05b7c5844d61904f6975b75d12b196c442e7c8",
    },
    "xornearest": {
        4: "a5902a8b9db709b537bab0b527c5eac7da7896997754f494d7c64c197b7209d6",
        6: "dc12b4501eff690ae21b06c39ea7ba666251febc8eab298de1769dab12f7b496",
    },
    "changes": {
        4: "5c72b6dd0d8a7833d85c3fefc0e3f27debe477958cb9905823d2e3e1a7173a2e",
        6: "b26b28686b79901805f7ce300dca6f407f6b16b08c453ad4c6e1cb84a4e97361",
    },
    "updates": {
        4: "1e1297f15ce22f25cbb3de7f1dc85334fd902a55964f0e1bc9e4dc589f9d3c58",
        6: "ac31ec57ec69da5a7f5e903e1440d4a34a00497aea654afff54134d50afd937f",
    },
    "keyslots": {
        4: "745ac5485a8dac651fdf21ca111500309d9098fa820986c386b68caf4f1b871c",
        6: "6aaac32febd2196398f81898aaa12e7f0433d26ab0ced9922d18bc98bddafa07",
    },
    "operands": {
        4: "aceefe47b0842b9f027e5fbcbd0e5f600e882d4024d43763bb2d5f3cfb3651c1",
        6: "7b76e4c94684fafc62e11894c6502bfc2c3251897ef417be02c00b5603255ac1",
    },
    "compute": {
        4: "6e25d4531237552f871a1decaf4ff1badf5cb3b94506967c12ebfc01c309e04b",
        6: "594e9db5d987eed9a359a1c1561e2dbf2fd5a859125e062e35869b3b3250bcae",
    },
    "reuse": {
        4: "fa333ebb3f82b248d87d2d5b3a92ad5cd769cd406f4f25a92cd1ad45285d5f25",
        6: "35ec06a5b3d6aaee506f7f4abd12cd9539ba1f7ac337e4ed6c87eada95fff21b",
    },
}


def cases(key):
    require(key in PANELS, "unregistered historical stride schedule")
    return historical.cases(key)


def read(key, cpu):
    require(key in PINS, "unregistered historical stride recording")
    return trial_feedback.read(key, cpu, archive="stride-history", pins=PINS, panels=PANELS)


def registrations():
    """Keep every old input, including cases without verdicts or matched native controls."""
    require(tuple(PANELS) == tuple(historical.PANELS) and CLIENTS == recent.CLIENTS,
            "different historical stride schedules or clients")
    previous, current = [], []
    launches = 0
    for key, original in historical.PANELS.items():
        panel, specs = PANELS[key], cases(key)
        require(panel == replace(original, clients=CLIENTS, cpus=(4, 6))
                and panel.registration == model.fingerprint(specs), "different historical stride plan")
        launches += 2 * len(specs) * (4 + 2 * panel.native_each_side)
        previous.extend(specs)
    recent.registrations()
    for key in recent.PANELS:
        current.extend(recent.cases(key))
    changes.distinct(current, previous)
    problems = {row["name"].split("/", 1)[0] for row in previous}
    require(len({row["name"] for row in previous}) == len(previous)
            and problems.isdisjoint(row["name"].split("/", 1)[0] for row in current),
            "overlapping historical stride problems or cases")
    return dict(clients=CLIENTS, cpus=(4, 6), schedules=tuple(PANELS), cases=len(previous),
                problems=len(problems), binaries=len({r["binary"] for r in previous}), launches=launches)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
