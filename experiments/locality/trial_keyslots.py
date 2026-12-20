"""Compare the same physical key layouts in the worker and the two direct clients."""
from dataclasses import replace
from functools import partial

from . import (default_model as model, keyslots, row_origins, trial_change_panel as previous, trial_counters,
               trial_entry as entry, trial_feedback, trial_final_rows, trial_v15r1 as worker, trial_xornearest)
from collect import require


PANEL = replace(row_origins.PANEL, clients=trial_final_rows.CLIENTS, cpus=(1, 3),
                prepare=partial(trial_feedback.prepare, group="keyslots", study=keyslots),
                registration="d811ba0c6945647e71477a268750567cc537297ff889d905ef7ab41e6b7af74c")
PINS = {
    1: "89b33de893b4f6824ad8d0fbe8ec0df268c33a56771ad18df3bead0e8ac8a7d1",
    3: "8d17ce7b39da4bbc18495ccdde841da48b7fec04cfcfd70b868a4ad15ea867a6",
}


def cases():
    items = [dict(name=r["case"], binary=r["binary_sha256"], stdin=r["input_sha256"],
                  stdout=r["expected_sha256"]) for r in worker.packets("keyslots")]
    items.sort(key=lambda s: s["name"])
    require(model.fingerprint(items) == PANEL.registration, "different key slot cases")
    return items


def registrations():
    old = [s for k in trial_final_rows.PANELS for s in trial_final_rows.cases(k)]
    old.extend(trial_xornearest.cases("xornearest"))
    old.extend(previous.cases())
    return previous.distinct(cases(), old)


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus and cpu in PINS, "unregistered key slot CPU")
    return trial_counters.pinned(f"keyslots-direct-cpu{cpu}.json.gz", PINS[cpu])


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, registrations, register=True)
