"""Separate row distance from origin order under the same two clients."""
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (benchmark, copied_rows, default_model as model, device_metrics, row_interleave,
               row_motion, row_walk, trial_counters, trial_entry as entry)
from collect import require

CLIENTS = dict(base=entry.CLIENTS["base"],
               plus="2c23586a6f3811e0e5f895588651bdcab402f5125293fd703c534da051f72c2b")
INPUTS = "row-origins-inputs.json.gz"
REGISTRATION = "d413f7303b4334829a760862dcb108d60ad57d62786a6d37d254b9e0d49deb45"
PINS = {
    1: "9f7ddabcbf6f7fb95b3115e935a1f4c924299ea7ffdaa9fca8426e59f991888c",
    2: "a1a5b97cc1a667b58db1ab744d6edec90c19c5d4a14bc8efce45cabac23358d5",
}


def register_cases(root, groups):
    """Write the exact bytes used by each case and keep any instruction oracle."""
    specs = []
    for group, programs in groups.items():
        for name, case in programs.items():
            raw = case.binary.read_bytes()
            binary, stdin = benchmark.sha(raw), benchmark.sha(case.stdin)
            if not (root / binary).exists():
                (root / binary).write_bytes(raw)
                (root / binary).chmod(0o700)
            if not (root / stdin).exists():
                (root / stdin).write_bytes(case.stdin)
            spec = dict(name=f"{group}/{name}", binary=binary, stdin=stdin, stdout=case.stdout_sha256)
            if case.instructions is not None:
                spec["instructions"] = case.instructions
            specs.append(spec)
    return sorted(specs, key=lambda s: s["name"])


def prepare(root):
    with TemporaryDirectory(dir=root) as directory:
        work = Path(directory)
        plan, copied = copied_rows.prepare(work)
        require(model.fingerprint(plan) == copied_rows.REGISTRATION, "different copied rows")
        groups = dict(copied=copied, walk=row_walk.build(work), motion=row_motion.build(work))
        # Both motion and interleave execute the same assembly.
        other = work / "interleave"
        other.mkdir()
        groups["interleave"] = row_interleave.prepare(other)[1]
        return register_cases(root, groups)


PANEL = entry.Panel(CLIENTS, REGISTRATION, prepare, (1, 2), native_each_side=4)


def cases():
    return trial_counters.pinned(INPUTS, REGISTRATION)


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus, "unregistered control CPU")
    return trial_counters.pinned(f"row-origins-cpu{cpu}.json.gz", PINS[cpu])


def checked(data, cpu, specs, frozen, panel=PANEL):
    groups = entry.checked(data, cpu, specs, frozen, panel)
    check_counters(groups)
    return groups


def check_counters(groups):
    for arms in groups.values():
        counts = set()
        for arm in CLIENTS:
            for row in arms[arm]:
                counters = {k: row[k] for k in trial_counters.FIELDS}
                counters["activity"] = {k: v for k, v in row["activity"].items() if k != "load_delay_x4"}
                counts.add(model.fingerprint(counters))
        require(len(counts) == 1, "non-delay control counters changed")


def timings(groups):
    """Score the first reading against all eight native times on its own core."""
    require(groups.keys() == set(PANEL.cpus) and len({frozenset(g) for g in groups.values()}) == 1,
            "different control cases")
    rows = {}
    for name in sorted(groups[PANEL.cpus[0]]):
        rows[name] = {}
        for cpu in PANEL.cpus:
            arms = groups[cpu][name]
            reference = model.native.twice_median(arms["native"])
            row = dict(native_x2=reference)
            for arm in CLIENTS:
                readings = [r["worker_ns"] for r in arms[arm]]
                row[arm] = dict(first_ns=readings[0], second_ns=readings[1],
                                delay=[r["activity"]["load_delay_x4"] for r in arms[arm]])
            rows[name][cpu] = row
    return rows


def summary(cohort):
    """Each case contributes its larger error across the two CPUs."""
    result = {}
    for arm in CLIENTS:
        errors = [max(device_metrics.factor(Fraction(2 * r[arm]["first_ns"], r["native_x2"]), 1)
                      for r in group.values()) for group in cohort]
        changed = sum(r[arm]["first_ns"] != r[arm]["second_ns"] for g in cohort for r in g.values())
        result[arm] = dict(device_metrics.spread(errors), repeat_changes=changed)
    return result


def compare(groups):
    rows = timings(groups)

    def cohort(later):
        return [g for name, g in rows.items() if name.startswith("interleave/") == later]

    return dict(screen=summary(cohort(False)), interleave=summary(cohort(True)), cases=rows)


def score(*, panel=PANEL, reader=read):
    specs, frozen = cases(), model.read_model()
    data = {cpu: reader(cpu) for cpu in panel.cpus}
    groups = {cpu: checked(run, cpu, specs, frozen, panel) for cpu, run in data.items()}
    require(len({(run["meta"]["machine"], run["meta"]["kernel"]) for run in data.values()}) == 1,
            "different control hosts")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=panel.clients,
                registration=REGISTRATION, launches=sum(len(r["rows"]) for r in data.values()), **compare(groups))


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, score, register=True)
