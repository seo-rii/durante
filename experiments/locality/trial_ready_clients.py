"""Run a single pair of clients across all five target-ready groups with repeated native grids."""
from dataclasses import replace

from . import (default_model as model, trial_change_panel as changes, trial_entry as entry, trial_ids_steps,
               trial_indexed_pairs, trial_join_pairs, trial_links_grid, trial_owner_span, trial_reload_pairs,
               trial_routing_sum)
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=trial_reload_pairs.CLIENTS["plus"])
REGISTRATIONS = {study.GROUPS[1]: study for study in
                 (trial_links_grid, trial_routing_sum, trial_owner_span, trial_ids_steps, trial_join_pairs)}
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(4, 6))
          for previous in (trial_indexed_pairs, trial_reload_pairs) for key, panel in previous.PANELS.items()}


def cases(key):
    require(key in REGISTRATIONS, "unregistered target-ready comparison")
    return REGISTRATIONS[key].cases()


def registrations():
    require(tuple(PANELS) == tuple(REGISTRATIONS), "different target-ready schedules")
    seen, problems, groups = [], set(), {}
    for key, study in REGISTRATIONS.items():
        panel, specs = PANELS[key], cases(key)
        require(panel.clients == CLIENTS and panel.cpus == (4, 6) and panel.native_each_side == 4
                and panel.registration == study.DIRECT == model.fingerprint(specs),
                "different target-ready comparison")
        names = {s["name"].split("/", 1)[0] for s in specs}
        require(names == study.BATCH.studies.keys() and not problems.intersection(names),
                "different target-ready problems")
        problems.update(names)
        groups[key] = changes.distinct(specs, seen)
        seen.extend(specs)
    return dict(clients=CLIENTS, groups=groups, problems=len(problems), cases=len(seen))


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["links-grid"], registrations, cohorts=PANELS)
