"""Compare live address pairs with one saved component after a store."""
from dataclasses import replace
from functools import partial

from . import (trial_change_panel as changes, trial_compute_pairs as previous, trial_entry as entry,
               trial_feedback, trial_v15r1 as worker)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus="8b9f175d19bfcdee58f01142322e019583ce80ba358c7208483353fb9d829646")
PANELS = {key: replace(panel, clients=CLIENTS) for key, panel in previous.PANELS.items()}
PANELS["reuse"] = replace(PANELS["compute"], prepare=partial(changes.prepare, batch=worker.REUSE_SET),
                          registration="3b6130afa089154e026e30c071c98c9995d79a235f0dd30395ac0ebed320c16d")
PINS = {
    "paired": {
        1: "e9f86a1cb2c8a4f90ac2c6361385f68d78c652bcf6de9615d343e79bfeb17ea9",
        3: "21e056c882305f70267bded95fc3b59c9a74852bf0fbf31ee9c2073d60edcc21",
    },
    "branches": {
        1: "6ccca5954354c3fd09e46ed11bb8b1c2c99c79d897bd8795e04d21a0c0f48261",
        3: "32631181e1caf63eeb5d9346ce56537da492f7ffba2488762fdeae0e6bec519f",
    },
    "xornearest": {
        1: "d2690e11975dfc7b5bafc7668a1e8d6990aba8faa35aedae75bfadfa5a0bafea",
        3: "d22d866e470a2459e31a2a7b3424cfcd5a99c8550dfb7500668e83310e41682a",
    },
    "changes": {
        1: "0c05d585117ac4e5d7880d3249d98e79db42c8aaebcff0ec9df9b377d2e5d0a9",
        3: "742aa44cef92dbb8865465725d1196a3a6fd73e2d1e5292a2fafe365e1876998",
    },
    "updates": {
        1: "4fcaef67b5fb087be02e7a1b1cae83019dc0c54a0a936cf06eda20a47b789f9d",
        3: "cdfa2ff948d40299c6f6cab45e08a24fc77460046011242831e570a8c3bc3fd5",
    },
    "keyslots": {
        1: "628a567e5fbfeb568271cd13b4ffa27e8bca420218e235f44dff36ccefcf224c",
        3: "abe5b556c1d7e5414ea1d09279bd53ed1045abde5fca0d40d198bab1afbec6fa",
    },
    "operands": {
        1: "9eb858d5d98e8bb0ae8045eae62c77d09e32d517b7b9d08df8218ff70c4bbccf",
        3: "7c4463724aa6e43fa29c3edf21690266a8e7aa93030010b76284edaccd95051d",
    },
    "compute": {
        1: "f41c7884815caf5f72cd2bd3c30fbe313744518ab8e761e482f56afc2a68494c",
        3: "d28f969f307aa62c9935e26716a6d7832ec6b1973ea96b5bd7a4bdfa6a943835",
    },
    "reuse": {
        1: "06bc17a7a3a978c9c395a9a2b4d6b14eb4fed26ebf2cc574bcb65d49ef5d8dac",
        3: "2424bdeb04889160e91933447ca35c1dec2b6a17654c98c4496a78c71a18fbf6",
    },
}


def read(key, cpu):
    require(key in PINS, "missing saved address comparison")
    return trial_feedback.read(key, cpu, archive="saved-update", pins=PINS, panels=PANELS)


def cases(key):
    if key == "reuse":
        return changes.worker_cases(key, PANELS[key].registration)
    return previous.cases(key)


def registrations():
    return changes.distinct(cases("reuse"), previous.earlier_cases() + previous.cases("compute"))


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["reuse"], registrations, register=True, cohorts=PANELS)
