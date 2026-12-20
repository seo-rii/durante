"""Check paired record fields against the same index feedback inputs."""
from dataclasses import replace
from functools import partial

from . import (row_origins, transducer, trial_automaton as automaton, trial_counters,
               trial_entry as entry, trial_feedback as feedback)

CLIENTS = dict(base=feedback.CLIENTS["plus"],
               plus="dfb3d5c831e73e2eeac38fc36eb976e2c872004f06aeb3e5c0bb3ca7edb9afdd")
PANELS = {k: replace(v, clients=CLIENTS) for k, v in feedback.PANELS.items()}
PANELS["transducer"] = replace(
    row_origins.PANEL, clients=CLIENTS,
    registration="c4e199068d30bf1819c9fa5312d8ca08b69901642ac6cc90ba097d40e4855bff",
    prepare=partial(feedback.prepare, group="transducer", study=transducer))
PINS = {
    "paired": {
        0: "6c3d3ffa02a566778ab5e4e85511f4f5f1461fbc2ccb5aea9645c867cc0c6a8b",
        3: "0f1821d145e23bb1365efbc9c9cdad42f1074950bad2a9e2a9e0f2ef1b7e0fe0",
    },
    "transducer": {
        1: "f0c071b89bf7eaae9acc5732e3ab8f591e475db32c280f6523535b856a9aaeb6",
        2: "babaf6c27b6f50b86c449392f27448bd512411f67998f95c40533d80011dcaec",
    },
    "walk": {
        1: "9ef51e84c341a1d4e7cbac2f4811a0b50677284b0dcb327e1c34a1bd649bd344",
        2: "85c74f2d128c24c44e5e890d66414c31d169524e57d2d2fff5b967acf10e572d",
    },
    "transfer": {
        1: "30b057c2ce63d3d01d995f96cf2038c3d55e8f21fb32e81b117aea6caff67101",
        2: "c5366d358966bb5d022d9b36d34c6ab5cb06d1247a94a85a5309f8b89f7d3fca",
    },
    "roads": {
        1: "22c18f35cb651b97db7c9e8d9551455807f13dace32d4b8084ca36746cdbde8d",
        2: "bca4a0a6d5966453c058b85f508f429dac7c15b4f5d15a6edce62d26c320da1d",
    },
}
read = partial(feedback.read, archive="record-walk", pins=PINS, panels=PANELS)


def cases(key):
    if key == "transducer":
        return trial_counters.pinned("transducer-inputs.json.gz", PANELS[key].registration)
    return feedback.cases(key)


def contrasts(rows):
    pairs = {f"{build}/{n}": (f"transducer/{build}/{n}/local", f"transducer/{build}/{n}/global")
             for build in transducer.BUILDS for n in transducer.SIZES}
    return automaton.compare_pairs(rows, pairs)


def score(*, panels=PANELS, reader=read):
    report = feedback.score(panels=panels, reader=reader)
    report["transducer"] = automaton.evaluate(
        panels["transducer"], partial(reader, "transducer"), cases("transducer"), contrasts)
    return report


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
