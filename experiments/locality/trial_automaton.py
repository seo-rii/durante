"""Compare two table layouts on a problem chosen after freezing the row sampler."""
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (automaton, default_model as model, device_metrics, row_origins as controls,
               trial_counters, trial_entry as entry)
from collect import require

REGISTRATION = "9aab9f774041846e30dae35343a04f0c7f92ccc74ab29bc50fb782524d1ebe1b"
PINS = {
    1: "4fab8d1a107d8e968fc3bc7f3bc058e5cbab0c0bdfb2b36b95c5b78a6130d660",
    2: "2cb1fe8ec478f4f56f6577524285c52f453c6c461af0bdb9b5d0af87ab4409fd",
}


def prepare(root):
    with TemporaryDirectory(dir=root) as tmp:
        plan, programs = automaton.prepare(Path(tmp))
        require(model.fingerprint(plan) == automaton.REGISTRATION and set(programs) == set(automaton.labels()),
                "different automaton build or inputs")
        return controls.register_cases(root, {"automaton": programs})


PANEL = replace(controls.PANEL, registration=REGISTRATION, prepare=prepare)


def cases():
    return trial_counters.pinned("automaton-inputs.json.gz", REGISTRATION)


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus, "unregistered transfer CPU")
    return trial_counters.pinned(f"automaton-cpu{cpu}.json.gz", PINS[cpu])


def contrasts(rows):
    """Keep the build and number of states fixed while changing the reachable set."""
    pairs = {}
    for build in automaton.BUILDS:
        for n in automaton.SIZES:
            name = f"automaton/{build}/{n}"
            pairs[name] = tuple(f"{name}/{order}" for order in automaton.ORDERS)
    return compare_pairs(rows, pairs)


def compare_pairs(rows, pairs):
    """Compare the second time to the first on each CPU separately."""
    require(2 * len(pairs) == len(rows) and {x for pair in pairs.values() for x in pair} == rows.keys(),
            "incomplete transfer contrasts")
    ratios, errors = {}, {arm: [] for arm in PANEL.clients}
    for name, (first, second) in pairs.items():
        ratios[name] = {}
        for cpu in PANEL.cpus:
            a, b = rows[first][cpu], rows[second][cpu]
            native = Fraction(b["native_x2"], a["native_x2"])
            item = dict(native=float(native))
            for arm in PANEL.clients:
                estimate = Fraction(b[arm]["first_ns"], a[arm]["first_ns"])
                item[arm] = float(estimate)
                errors[arm].append(device_metrics.factor(estimate, native))
            ratios[name][cpu] = item
    return dict(ratios=ratios, relative={arm: device_metrics.spread(v) for arm, v in errors.items()})


def evaluate(panel, reader, specs, contrasts, *, check=entry.checked):
    frozen = model.read_model()
    runs = {cpu: reader(cpu) for cpu in panel.cpus}
    groups = {cpu: check(data, cpu, specs, frozen, panel) for cpu, data in runs.items()}
    require(len({(run["meta"]["machine"], run["meta"]["kernel"]) for run in runs.values()}) == 1,
            "different transfer hosts")
    rows = controls.timings(groups)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=panel.clients,
                registration=panel.registration, launches=sum(len(run["rows"]) for run in runs.values()),
                cases=rows, absolute=controls.summary(rows.values()), **contrasts(rows))


def score(*, panel=PANEL, reader=read):
    return evaluate(panel, reader, cases(), contrasts)


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, score, register=True)
