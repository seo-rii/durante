"""Run one installed and one experimental library on both sets of worker inputs."""
from dataclasses import replace

from . import (default_model as model, trial_change_panel as changes, trial_entry as entry,
               trial_saved_update as historical, trial_terminal_pairs as recent)
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=recent.CLIENTS["plus"])
HISTORY = tuple(historical.PANELS)
READY = tuple(recent.PANELS)
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(4, 6))
          for source in (historical, recent) for key, panel in source.PANELS.items()}


def cases(key):
    require(key in PANELS, "unregistered common client schedule")
    return (historical if key in HISTORY else recent).cases(key)


def registrations():
    """Check disjoint coverage without combining verdicts from different servers."""
    require(tuple(PANELS) == HISTORY + READY and CLIENTS == dict(base=model.R1_CLIENT, plus=recent.CLIENTS["plus"]),
            "different common client selection")
    batches, totals = [], {}
    for label, source in (("history", historical), ("ready", recent)):
        specs = []
        launches = 0
        for key, original in source.PANELS.items():
            panel = PANELS[key]
            rows = cases(key)
            require(panel == replace(original, clients=CLIENTS, cpus=(4, 6))
                    and model.fingerprint(rows) == panel.registration, "different common client schedule")
            launches += 2 * (4 + 2 * panel.native_each_side) * len(rows)
            specs.extend(rows)
        require(len({row["name"] for row in specs}) == len(specs), "repeated common client case")
        batches.append(specs)
        totals[label] = dict(cases=len(specs), problems=len({r["name"].split("/", 1)[0] for r in specs}),
                             binaries=len({r["binary"] for r in specs}), launches=launches)
    changes.distinct(batches[1], batches[0])
    problems = [{r["name"].split("/", 1)[0] for r in batch} for batch in batches]
    require(problems[0].isdisjoint(problems[1]), "overlapping worker problems")
    return dict(clients=CLIENTS, schedules=tuple(PANELS), cpus=(4, 6), **totals)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
