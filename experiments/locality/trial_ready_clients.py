"""Run a single pair of clients across all five target-ready groups with repeated native grids."""
from dataclasses import replace

from . import (default_model as model, trial_change_panel as changes, trial_entry as entry, trial_ids_steps,
               trial_feedback, trial_indexed_pairs, trial_join_pairs, trial_links_grid, trial_owner_span, trial_reload_pairs,
               trial_routing_sum)
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=trial_reload_pairs.CLIENTS["plus"])
REGISTRATIONS = {study.GROUPS[1]: study for study in
                 (trial_links_grid, trial_routing_sum, trial_owner_span, trial_ids_steps, trial_join_pairs)}
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(4, 6))
          for previous in (trial_indexed_pairs, trial_reload_pairs) for key, panel in previous.PANELS.items()}
PINS = {
    "links-grid": {
        4: "0f7643cd7d51faff2c5cb3c971dc2d15a37403e5f3f1307f2ffc7cce32bc9bda",
        6: "1446f431542ba754378d8c945a627557f98de2c55b3f41903314cbbbf9904c9f",
    },
    "routing-sum": {
        4: "87fe07764c1bc4615ec9acd7408e8efd24549bb6ebfa841b1a1bbd06262a86ee",
        6: "86e88605d0ed3ec802122332bc74a7e4b7407c786d6db307fa6aee4ed60a0c37",
    },
    "owner-span": {
        4: "914e7d34153d2e7ef934a501d7baa8295f2662877be9fa67d5cde0bcf544f90e",
        6: "60641a34049e332aea2488e390ad6ddaeb810ee9ad1aacafa7a1a29a5c67794c",
    },
    "ids-steps": {
        4: "4211af19daea61bbc52e072d7d4d43797030cba1b60a6f9352eda7900fe2e521",
        6: "497dbe0da59b983998d9b806ceb61a95fa8af31f0d6dc5958c5a7a30f3624679",
    },
    "join-pairs": {
        4: "6f6312bd2c77fc973c381fa1c32f2fde17c89acfd6c6250c09a6050510b0b97c",
        6: "d2044fc7426e39e37bd6ad2c65cf717128346a9ea68111c620c154b5088f504b",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered target-ready clients")
    return trial_feedback.read(key, cpu, archive="ready-clients", pins=PINS, panels=PANELS)


def cases(key):
    require(key in REGISTRATIONS, "unregistered target-ready comparison")
    return REGISTRATIONS[key].cases()


def verify_plan(panels, registrations, clients):
    require(tuple(panels) == tuple(registrations), "different target-ready schedules")
    seen, problems, groups = [], set(), {}
    for key, study in registrations.items():
        panel, specs = panels[key], study.cases()
        require(panel.clients == clients and panel.cpus == (4, 6) and panel.native_each_side == 4
                and panel.registration == study.DIRECT == model.fingerprint(specs),
                "different target-ready comparison")
        names = {s["name"].split("/", 1)[0] for s in specs}
        require(names == study.BATCH.studies.keys() and not problems.intersection(names),
                "different target-ready problems")
        problems.update(names)
        groups[key] = changes.distinct(specs, seen)
        seen.extend(specs)
    return dict(clients=clients, groups=groups, problems=len(problems), cases=len(seen))


def registrations():
    return verify_plan(PANELS, REGISTRATIONS, CLIENTS)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["links-grid"], registrations, cohorts=PANELS)
