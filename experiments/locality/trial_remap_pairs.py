"""Use one pair of clients for all historical and target-ready inputs, including two fresh problems."""
from dataclasses import replace
from functools import partial

from . import (trial_access_pilots as pilots, trial_badge_aisle as fresh, trial_change_panel as changes,
               trial_entry as entry, trial_feedback, trial_ready_clients, trial_saved_update as historical,
               trial_stride_pairs as previous, trial_uniform_pairs as common)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus=pilots.REMAP)
HISTORY = tuple(historical.PANELS)
DEVELOPMENT = tuple(previous.PANELS)
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
READY = tuple(REGISTRATIONS)
TARGETS = dict(previous.PANELS)
TARGETS[NEW] = replace(TARGETS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                       registration=fresh.DIRECT)
PANELS = {k: replace(p, clients=CLIENTS, cpus=(4, 6)) for k, p in (historical.PANELS | TARGETS).items()}
PINS = {
    "paired": {
        4: "7192e1c7127ea9f65a8bc36a6350fcc0a887e36a123fb8b13bfeb611c1d0d789",
        6: "ea4bafefba634c687c4ed8a0d62076cb31aaa67d88e1ccf68b8ae04f4fdeddb0",
    },
    "branches": {
        4: "b34144f42325936319217fb3852c2db8178c11aae010f55237a7299b94a970fa",
        6: "19710ca0b224d19b8511378503bade64ff77dfbdb7cfd6aef3e82eaad598741c",
    },
    "xornearest": {
        4: "ba786a6c4f894f2c4cbfaef88e3d1e7e1ce5ea2cedfa4f0eb2c9cbf4ad25d50a",
        6: "4593a531e4d19c72f31c98a9ad082c19d8325907fc1122a2f3abe1abdc5e1480",
    },
    "changes": {
        4: "123eb55f32432c1ce7b7528a8e81315639da2a2dc77b51d746474586555d8aed",
        6: "386d9020e5d74801da1e6cbc0f9056a03e0e66b7d005d234b4dea57f898e0167",
    },
    "updates": {
        4: "fe367fa8a0614d7d5d22e04284fdecfbd18146053a002c0f34b1b033128ba06f",
        6: "5d6e41719804b45529d0a80f9689dc4a55db4fc515b408ffe22f1635ec0b1fa1",
    },
    "keyslots": {
        4: "4ba3867c8f7bde37010094bd7f8dc56363c432b9daff9c08b520f233e9763b81",
        6: "bd1f46ebf97e0aa542175abd029eeb50228c65761a5f70b29bf2c44becc74b25",
    },
    "operands": {
        4: "afffddf6aca61e6af180cbde58a42458c46b015491e6e66b4e5b95bdb1e7ade3",
        6: "fbd4bb4f8b3f99b2d46dc678bc06378ad7855457738ac03c7d55b0157e41aa4a",
    },
    "compute": {
        4: "50ca7c2c97b5ba7e591d10606169220e6bdacd2668fabe35c3aa1f30bfa6424f",
        6: "25dbe312141fdfaa5fb7448ae069d54ba57d6b93a3fdb94245b7fe9a86b81837",
    },
    "reuse": {
        4: "a7a1aecb336490e013dbbd5ef07b60621e6ca18773ccc0a14d69f9be07ad5eea",
        6: "9e5564ea4b39789c851ea976a0fbebde49f8b6f4e0fa043dd1704d93255e4d09",
    },
    "links-grid": {
        4: "53461b07775500a1b03b9d51634a5fcb0ab1d04cecee3b88a099cfefa6d6496a",
        6: "b07f317ca2f9708a1fa0f346075cb7a736188487169497b2225493a1fd15f599",
    },
    "routing-sum": {
        4: "fc742712acc6f5cde986f9c370fbf1113517d91fce0d2edca0bd37416cee5a61",
        6: "0d87c4bc1c3fcb6be6e79d64da8c2d46533d3476f9937ab449f79453adfb3108",
    },
    "owner-span": {
        4: "8920db8eada3429890c0f49fb94ce97374f902590cd20140b0fa99162a2ced65",
        6: "28e0ee65c3a028012445f8e11553377bda21cbe1d147ebab6aa554286f92d0ae",
    },
    "ids-steps": {
        4: "4876f76c7eaebf4f3ac7475ffcaefedaf2e771f167c4983137fbab0bb162c3bc",
        6: "b151de2e663fae71679921b8084912a76a3ab49fd2ae4598d3fcec16e07f34d8",
    },
    "join-pairs": {
        4: "e9f99b1ba2bfc9c58f4f91a88f5178099419a992d8e2cb3238fa93d9375f4faf",
        6: "4fea7ff02628f186a0a67ad113b00839604fea26b530564be8e4421a27076974",
    },
    "price-flow": {
        4: "9f4b37f52287356ba2cf0cbc95021846fd318ccf9240fb7df767d6dfcf36e822",
        6: "4b53b539ed12435faad54d576bde9c3266bd41e2f420e736f58f521ce74b4643",
    },
    "depot-zone": {
        4: "8afbf2e04b3b8270d0be1f46dc4a74ec9feb146dc81c3549dea9d7b603155c9b",
        6: "573fcdf1e234554b5b4ee440d052be55ee97bc96358d0b07996f9114929b35b5",
    },
    "badge-aisle": {
        4: "e1650895e63414eb8020bbeb76da58353afebc2469b617c51f10df277f0d9ff3",
        6: "7d9217291b4d89e5cef77779f5f5430e6c39541cac65b86c43f3305473b5ee28",
    },
}


def cases(key):
    require(key in PANELS, "unregistered remapping schedule")
    return historical.cases(key) if key in HISTORY else REGISTRATIONS[key].cases()


def read(key, cpu):
    require(key in PINS, "unregistered remapping recording")
    return trial_feedback.read(key, cpu, archive="remap", pins=PINS, panels=PANELS)


def registrations():
    require(CLIENTS == dict(base=previous.CLIENTS["plus"], plus=pilots.REMAP)
            and tuple(PANELS) == HISTORY + READY and tuple(TARGETS) == READY == (*DEVELOPMENT, NEW),
            "different remapping client selection")
    trial_ready_clients.verify_plan({k: PANELS[k] for k in READY}, REGISTRATIONS, CLIENTS)
    fresh.registrations()
    return common.verify(PANELS, CLIENTS, historical.PANELS, TARGETS, cases)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
