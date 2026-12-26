"""Measure the original and signed-link clients on the new worker inputs."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (default_model as model, row_origins, trial_counters, trial_entry as entry,
               trial_final_rows as previous, trial_v15r1 as worker, trial_xornearest)
from collect import require


def prepare(root, *, batch=worker.CHANGE_SET):
    """Use the binary, input and output bytes from the worker registration."""
    cases = []
    for name, study in batch.studies.items():
        with TemporaryDirectory(dir=root) as tmp:
            plan, programs = study.prepare(Path(tmp))
            require(model.fingerprint(plan) == study.registration and set(programs) == set(study.labels()),
                    "different change panel inputs")
            cases.extend(row_origins.register_cases(root, {name: programs}))
    return sorted(cases, key=lambda s: s["name"])


PANEL = replace(row_origins.PANEL, clients=previous.CLIENTS, prepare=prepare,
                registration="3afac0e29e167cb1737c8f3c204bb120e57366e0738d9e10150441e6bdf94ae1")
PINS = {
    1: "a3969e270d968439c678ba988bc9e30da4aa520504f73232462e7dee104d6012",
    2: "7243c1aac09fa229d6ea8e52ba7c109db44c8e19b2b5d614d74068be411d576f",
}


def worker_cases(group, registration):
    return direct_cases(worker.packets(group), registration)


def direct_cases(packets, registration):
    items = [dict(name=r["case"], binary=r["binary_sha256"], stdin=r["input_sha256"],
                  stdout=r["expected_sha256"]) for r in packets]
    items.sort(key=lambda s: s["name"])
    require(model.fingerprint(items) == registration, "different change panel cases")
    return items


def cases():
    return worker_cases("changes", PANEL.registration)


def distinct(new, old):
    """Shared answers are valid. An executable or input shared with a previous study is not."""
    for column in ("name", "binary", "stdin"):
        require({s[column] for s in new}.isdisjoint(s[column] for s in old), "repeated " + column)
    return dict(previous_cases=len(old), cases=len(new), binaries=len({s["binary"] for s in new}),
                inputs=len({s["stdin"] for s in new}))


def registrations():
    old = [s for key in previous.PANELS for s in previous.cases(key)]
    old.extend(trial_xornearest.cases("xornearest"))
    return distinct(cases(), old)


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus and cpu in PINS, "unregistered change panel CPU")
    return trial_counters.pinned(f"change-panel-cpu{cpu}.json.gz", PINS[cpu])


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, registrations, register=True)
