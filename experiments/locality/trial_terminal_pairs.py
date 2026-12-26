"""Compare the same two clients when a lookup selects another read or a counter update."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_entry as entry, trial_feedback, trial_price_flow as fresh,
               trial_ready_clients as previous)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="9cf6f10e6fc99d0b1cd5456bce2802e2d38eab1944074ca4bcf61c154fc59d57")
DEVELOPMENT = tuple(previous.PANELS)
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in previous.PANELS.items()}
PANELS[NEW] = replace(PANELS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                      registration=fresh.DIRECT)
PINS = {
    "links-grid": {
        4: "a0e35454f9ebda7da5ace030770ec082e8c5db1ac729d5eae7de0fec38f239d6",
        6: "de2c3c24fb437fc5849458e701c0579fef2ff9b46fdaea2234bf4601225ca7c1",
    },
    "routing-sum": {
        4: "15fa2fb3041e29c546c6df3080f28fc1d2cbcebd410bb026d41d32080b33571a",
        6: "ebcfc4ccbec21d0f2302410ff70b7af3b6da9ec1a89cbea6db5a3a71c8953fdd",
    },
    "owner-span": {
        4: "1f0d8d62ded3050f04bdea6039bdd90d9a08f84ff208b949e8cf53d7214d56fc",
        6: "db35e822baabd622475d5520d718d7f20aadbafd5f7a6447788330d4eba42374",
    },
    "ids-steps": {
        4: "cfcb23402ff975663d92fabdf807725f7c1c90ccec549b15d07373822fcd486d",
        6: "d1fc27f18ef6acb329ef773e016b5445ff3ddaef4771ee7133bd414770481f5e",
    },
    "join-pairs": {
        4: "0e88a11cfe883c3dc08f088c0833492ca5ce5ea9683aaecd6b56954ca0eb61c4",
        6: "2852c64391b39db11f0b7133bd3abad81f4f84a67af2f9f2dc52ee000bc5f319",
    },
    "price-flow": {
        4: "2e66196d1b9240e024e0a0b88bbb08eed9c5a00e0657120c3dd6a512d8e6bedb",
        6: "d0fc9e6c34c77a151d971f5d93dd30f3a0adba1e47e07b476b2f68f2d85a1f32",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered dependent access recording")
    return trial_feedback.read(key, cpu, archive="terminal-access", pins=PINS, panels=PANELS)


def cases(key):
    require(key in REGISTRATIONS, "unregistered dependent access comparison")
    return REGISTRATIONS[key].cases()


def registrations():
    return previous.verify_plan(PANELS, REGISTRATIONS, CLIENTS)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS[NEW], registrations, register=True, cohorts=PANELS)
