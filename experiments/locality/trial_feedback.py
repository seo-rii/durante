"""Measure table index feedback against the earlier row cadence detector."""
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (default_model as model, feedback_walk, row_origins, trial_automaton as automaton,
               trial_cadence, trial_counters, trial_entry as entry, trial_origins, waypoints)
from collect import require

CLIENTS = dict(base=trial_cadence.CLIENTS["plus"],
               plus="d61cff0694b9f0491aec2a5f782ca02b7e642ed50c45e6490d831b47d8094ba7")
WALK = "c5626afddf7815d5407de76c5ced1c6e21a050a5e4845f5a0956fcd348386994"
ROADS = "be8b697bf0ebbfc7f0ccc906781fcc563215ca31419f7b89f8ffda9a901e1b48"
PINS = {
    "paired": {
        0: "7a6a3e4ee89cf17a56e3e2d9465cf85f257661575cef7fc158784d8998ee0a6a",
        3: "168d16a898a07cd4acd798d827f2749323286a2ac0c95438df018916bf674506",
    },
    "walk": {
        1: "eab185ed3e5253daecf09f9f103d92d2bee24f7e339dd00aa9bce7be6ba36031",
        2: "1cd6688d9c294fcbc91cb0f7abf40e074552e9d29315ada2c8942183e94d5de2",
    },
    "transfer": {
        1: "4885842284b458308978e4dff01619da1fe1d617a578635cc5dc6e99e9465c80",
        2: "4811bade1c2c980fbbaf31fc52d5d503cf4612e423df63ba8611215a487fe18a",
    },
    "roads": {
        1: "30222e4fca21973ec14f83672f32368e91db139b9a35840ecff89c10d55e3a99",
        2: "6bef2163d26bbcfaf64ed88d035bb1027e36027645eea59400f7b2069d2c2e35",
    },
}


def prepare(root, group, study):
    with TemporaryDirectory(dir=root) as tmp:
        plan, programs = study.prepare(Path(tmp))
        require(model.fingerprint(plan) == study.REGISTRATION, "different feedback inputs")
        return row_origins.register_cases(root, {group: programs})


PANELS = dict(
    paired=entry.Panel(CLIENTS),
    walk=replace(row_origins.PANEL, clients=CLIENTS, registration=WALK,
                 prepare=partial(prepare, group="walk", study=feedback_walk)),
    transfer=replace(automaton.PANEL, clients=CLIENTS),
    roads=replace(row_origins.PANEL, clients=CLIENTS, registration=ROADS,
                  prepare=partial(prepare, group="waypoints", study=waypoints)),
)


def cases(key):
    if key == "paired":
        return entry.cases()
    if key == "transfer":
        return automaton.cases()
    require(key in ("walk", "roads"), "unregistered feedback inputs")
    prefix = "feedback" if key == "walk" else "waypoints"
    return trial_counters.pinned(f"{prefix}-inputs.json.gz", PANELS[key].registration)


def read(key, cpu, *, archive="feedback", pins=PINS, panels=PANELS):
    require(key in panels and type(cpu) is int and cpu in panels[key].cpus, "unregistered feedback archive")
    prefix = archive if key == "paired" else f"{archive}-{key}"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", pins[key][cpu])


def pairs(key):
    if key == "walk":
        return {f"{form}/{size}": (f"walk/{form}-independent-{size}", f"walk/{form}-loaded-{size}")
                for form in feedback_walk.FORMS for size in feedback_walk.SIZES}
    require(key == "roads", "unregistered feedback contrast")
    return {f"{build}/{n}": (f"waypoints/{build}/{n}/local", f"waypoints/{build}/{n}/wide")
            for build in waypoints.BUILDS for n in waypoints.SIZES}


def comparison(key, *, panels=PANELS, reader=read):
    check = row_origins.checked if key == "walk" else entry.checked
    contrast = partial(automaton.compare_pairs, pairs=pairs(key))
    return automaton.evaluate(panels[key], partial(reader, key), cases(key), contrast, check=check)


def score(*, panels=PANELS, reader=read):
    return dict(paired=trial_origins.score(panel=panels["paired"], reader=partial(reader, "paired")),
                walk=comparison("walk", panels=panels, reader=reader),
                transfer=automaton.score(panel=panels["transfer"], reader=partial(reader, "transfer")),
                roads=comparison("roads", panels=panels, reader=reader))


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
