"""Test a common startup cost and clock rate without fitting to deadline votes."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
import json
from statistics import median

from . import (device_metrics as metrics, phase_replay, phase_summary, trial_limits as limits, trial_rate, trial_replay as replay,
               trial_worker as worker)
from collect import require


@dataclass(frozen=True)
class Clock:
    factor: Fraction = Fraction(1)
    offset: Fraction = Fraction(0)

    def __call__(self, ns):
        return self.factor * ns + self.offset

    def parameters(self):
        return dict(rate=str(self.factor), offset_ns=str(self.offset))


def fit(observed):
    """Each build and input contributes one point, averaged over the two CPUs."""
    rate = trial_rate.rate(observed)
    points = [(Fraction(sum(r["plus"] for r in pair), 2),
               Fraction(sum(r["target_x2"] for r in pair), 4)) for pair in observed.values()]

    def intercept(slope):
        return median(y - slope * x for x, y in points)

    # Split on estimates alone, keeping ties together. The two group
    # medians avoid giving a few long programs most of the leverage.
    middle = median(x for x, _ in points)
    low = [(x, y) for x, y in points if x <= middle]
    high = [(x, y) for x, y in points if x > middle]
    scaled = Clock(rate)
    joint = scaled
    if high:
        dx, dy = (median(b) - median(a) for a, b in zip(zip(*low), zip(*high), strict=True))
        slope = dy / dx
        offset = intercept(slope)
        if slope > 0 and offset >= 0:
            joint = Clock(slope, offset)
    return dict(rate=scaled, startup=Clock(offset=max(Fraction(0), intercept(1))), joint=joint)


def load(batch, study):
    require(study["candidate"] == phase_replay.WRITEBACK.candidate
            and study["panels"].keys() == batch.studies.keys(), "different meter or panel")
    return measurements(batch, study["panels"])


def measurements(batch, panels, *, receipts=None):
    require(panels.keys() == batch.studies.keys(), "different worker panel")
    specs = limits.registered(batch)
    runs = [limits.read(cpu, batch) for cpu in worker.CPUS] if receipts is None else receipts
    cells = limits.vote_cells(runs, specs, deadlines=batch.deadlines)
    values = worker.finish_times(runs, specs, max(batch.deadlines))
    return dict(specs=specs, cells=cells, panels=panels, deadlines=batch.deadlines, finishes=values,
                observed=worker.observations(panels, values))


def disjoint(groups):
    problems, binaries = set(), set()
    for group in groups:
        require(problems.isdisjoint(group["panels"]), "repeated problem")
        problems.update(group["panels"])
        hashes = {spec["binary_sha256"] for spec in group["specs"]}
        require(binaries.isdisjoint(hashes), "repeated executable")
        binaries.update(hashes)


def ratios(methods, reading):
    """A common offset preserves order but can shrink the predicted gap."""
    return metrics.spread(max(metrics.factor(Fraction(a[reading], b[reading]),
                                              Fraction(a["target_x2"], b["target_x2"]))
                              for a, b in zip(left, right, strict=True)) for left, right in methods)


def evaluate(folds):
    totals, by_limit = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    rows, methods, parameters = [], [], {}
    cases = 0
    for name, group, clocks in folds:
        specs, panels = group["specs"], group["panels"]
        cases += len(specs)
        parameters[name] = {k: clock.parameters() for k, clock in clocks.items()}
        observed = {key: [dict(r, **{k: fn(r["plus"]) for k, fn in clocks.items()}) for r in pair]
                    for key, pair in group["observed"].items()}
        rows.extend(observed.values())
        for a, b in zip(specs[::2], specs[1::2], strict=True):
            left, right = ((s["problem"], s["label"]) for s in (a, b))
            if left in observed and right in observed:
                methods.append((observed[left], observed[right]))

        def record(source, report, keys):
            for cpu, key in zip(worker.CPUS, keys, strict=True):
                label = f"{source}_cpu{cpu}"
                totals[label].update(trial_rate.counts(report, key))
                for ms, part in report["by_limit"].items():
                    by_limit[ms][label].update(part["held_out"][key])

        # Censored cases still have valid deadline votes. Project every
        # estimate before looking at the first pass on either CPU.
        for key, clock in {"plus": Clock(), **clocks}.items():
            projected = trial_rate.rescaled(panels, clock.factor, clock.offset)
            report = limits.predictions(specs, group["cells"], projected, "scaled", deadlines=group["deadlines"])
            record(key, report, ("forward", "reverse"))
            if key == "plus":
                record("worker", report, ("cpu0", "cpu2"))
    readings = ("worker", "plus", "rate", "startup", "joint")
    return dict(cases=cases, completed=len(rows), parameters=parameters, decisions=totals, by_limit=by_limit,
                absolute=worker.absolute(rows, readings) if rows else {},
                method_ratios={k: ratios(methods, k) for k in readings} if methods else {})


def score():
    campaign = phase_replay.WRITEBACK
    studies, batches = phase_summary.studies(campaign)
    history = {k: load(batch, studies[k]) for k, batch in batches.items()}
    disjoint(history.values())

    def training(exclude=None):
        return {key: pair for k, group in history.items() if k != exclude
                for key, pair in group["observed"].items()}

    frozen = fit(training())
    validation = evaluate((k, group, fit(training(k))) for k, group in history.items())
    fresh = load(limits.DENSITY, replay.transfer_score(replay.DENSITY))
    disjoint([*history.values(), fresh])
    return dict(authority="diagnostic_only", candidate=campaign.candidate, cross_validation=validation,
                held_out=evaluate([("density", fresh, frozen)]))


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
