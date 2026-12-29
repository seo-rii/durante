"""Test the checked remap client on both worker populations and a new sequential control."""
from dataclasses import replace
from functools import partial

from . import (trial_access_pilots as pilots, trial_change_panel as changes, trial_entry as entry,
               trial_feedback, trial_ready_clients, trial_remap_pairs as previous,
               trial_stamp_queue as fresh, trial_uniform_pairs as common)
from collect import require


CLIENTS = dict(base=previous.CLIENTS["plus"], plus=pilots.GUARD)
HISTORY = previous.HISTORY
DEVELOPMENT = previous.READY
NEW = fresh.GROUPS[1]
REGISTRATIONS = {**previous.REGISTRATIONS, NEW: fresh}
READY = tuple(REGISTRATIONS)
TARGETS = dict(previous.TARGETS)
TARGETS[NEW] = replace(TARGETS[DEVELOPMENT[-1]], prepare=partial(changes.prepare, batch=fresh.BATCH),
                       registration=fresh.DIRECT)
PANELS = {k: replace(p, clients=CLIENTS) for k, p in previous.PANELS.items()}
PANELS[NEW] = replace(TARGETS[NEW], clients=CLIENTS)
PINS = {
    "paired": {
        4: "94410c13a81e2f4e361dd899b11f06d0cd09f92afa976f56a2920e7a6f425b60",
        6: "6fe7fdea6d0113d8c432ffe1d015f57699f7d96bb18dd1871ba427930b05996a",
    },
    "branches": {
        4: "0e29b4e3ccb3a9669d476cc71d46b1170b452c4b147dd1fff75ba55c3a8abd12",
        6: "ff782c3556a133cddc7e373084c8d9e4b501a80803f35701cbe66673415ecd17",
    },
    "xornearest": {
        4: "9f68886bfa8ab1b667f6a6685ae7f28434afe859d4f67936cebbc8ec7949d1a4",
        6: "feed92c9dee892dc1212b21fe3c60aeeab8040c07973da82f0f2dc4d3b97ee7d",
    },
    "changes": {
        4: "9714b91aa3b81e8f272f4dc258f00e18ec251487560cc88c5d8e3444bfda4972",
        6: "1a9afaf62c01d544dcb923c5e954ed7dcec7257f67525d64937ccaa66423b9b5",
    },
    "updates": {
        4: "c7d1ba2a20ea4a9d51899c7ecf828b8f97cb39ec44aa657128943ef64eb139b4",
        6: "d934ce299a55c3a73a28bbec92c9d0134e354b5c651176a2357ddb18b431e44f",
    },
    "keyslots": {
        4: "bc9872d063c538079cc46d03c8689ec93d0ece8c796f6ae71391ebdd9c24a3ea",
        6: "00690275d336399f410bda8e4b59b851ecd386d8a19841d6e0a578d8644dbd73",
    },
    "operands": {
        4: "c1522be879cb4633b4c83f52cbf48ea65c0aa81321038abf9bee47172c575de2",
        6: "73ba916177a15484f84f6de139e3c60500198b29220313d94d4e25e660cf2ca8",
    },
    "compute": {
        4: "5c5c8bfd6651df312e84826cc60452073a4ffa76a6abbd57e7ec10ef06939049",
        6: "c70f038782a4633f8a6e8f309f13cc5b6f0a98c823eeb5f8d659a8004e992e27",
    },
    "reuse": {
        4: "b2a00e8a67972ef3afcf1f6902b9b652c86a0e7355e2256b1f600e0eef7b20e3",
        6: "5a2d9f5dc22a7be7fe888900423978034ec1371b7fc9004248493c5ab2744936",
    },
    "links-grid": {
        4: "7351099906e264f6727c4d510f329e73e228bdc784b055a6db22c6a2fbada90a",
        6: "1e1dcb04045777c82f73c07a2af22121853b6eb441074357cd606d92554493bd",
    },
    "routing-sum": {
        4: "b6cfeb2cc097f64fe6c5dfb0616b36818cec007b366937f4ef4a06e81c729ec0",
        6: "31849e5b9fcc69bc132e50b9c072900f7966e682189de8be8d39fda1da442d4c",
    },
    "owner-span": {
        4: "a465c726ebf1f459af067cf1d08c1dbb730a452c8109d1d025faf5de2a8163d1",
        6: "84269e753c290fda3caf722437503ddd7103019c8bc3f46fc78fb113974b0d4d",
    },
    "ids-steps": {
        4: "21505b5aa89822988979b937c3e0c6dd59449355423f65e70a1faa242b76c584",
        6: "84248816af1572d864790f62526627d96632fd4f979fdf1c2f71909cbb20e9cb",
    },
    "join-pairs": {
        4: "499d16d6bc431316e2d7f38cf12c765a8402f958de41454da5bc132655afc2df",
        6: "a948aa583b8b66abf78db19ec88553f251f7bd172e8da4b0feb55fc7bf956267",
    },
    "price-flow": {
        4: "fc6fa4cb827417766fd2aa1f7990f99a1204f724b21a1f072d4565bbf8438078",
        6: "88ff64f52f400d9980f48d516fd589d655746a64366ebbff1d7eeb8b204be510",
    },
    "depot-zone": {
        4: "a5d88c9ea76e05201c77e4e95871c0dcae112ab4cb63727b28f75708a1fbb260",
        6: "167744bc2a8f7a5014988ebc1a2463a2df4ea720453d6a69091c00fab5fdb7da",
    },
    "badge-aisle": {
        4: "b1273d949b5a790e7b86321b137fc0d45283c3d6cb9ad02eff732a87d6eb7797",
        6: "7d55609726086a311d99f36942954d4cc0d15b8ac107c5daabecb41f7c9b9fb4",
    },
    "stamp-queue": {
        4: "ca4886f1c3fde1414f69f1ae2fb2c3c6e135778e0b5937d49309654e72ca689a",
        6: "45b32f9b1451bf40a6d1a3188be26466ae1367d8bef77cbcdb92428cd525d7e3",
    },
}


def cases(key):
    require(key in PANELS, "unregistered checked remap schedule")
    return fresh.cases() if key == NEW else previous.cases(key)


def read(key, cpu):
    require(key in PINS, "unregistered checked remap recording")
    return trial_feedback.read(key, cpu, archive="guard", pins=PINS, panels=PANELS)


def registrations():
    require(CLIENTS == pilots.PILOTS["guard"][2] and CLIENTS["base"] == previous.CLIENTS["plus"]
            and tuple(PANELS) == HISTORY + READY and tuple(TARGETS) == READY == (*DEVELOPMENT, NEW),
            "different checked remap pair or schedules")
    trial_ready_clients.verify_plan({k: PANELS[k] for k in READY}, REGISTRATIONS, CLIENTS)
    fresh.registrations()
    return common.verify(PANELS, CLIENTS, previous.historical.PANELS, TARGETS, cases)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
