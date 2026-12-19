"""Compare two single worker clocks on the very same installed v15r1 reports."""
import json
from math import sqrt
from typing import NamedTuple

from . import (default_model as model, trial_installed, trial_package as package, trial_projection as projection,
               trial_startup as startup, trial_v15r1, trial_worker as worker, worker_clock)
from collect import require


def sparse_ticks(work, instructions):
    """Additional exposure where few samples have an address but many of those change region."""
    b, a, r = work["blocks"], work["addresses"], work["regions"]
    require(0 <= r <= a <= b, "inconsistent address samples")
    if not r or b == a:
        return 0
    # Fraction of new regions, discounted for a small footprint, times
    # uncovered samples per address (at most 63). Give less weight where
    # the ordinary pressure or load delay already accounts for stalls.
    pressure = work["pressure_x128"] + 32 * work["load_delay_x4"]
    numerator = instructions * r * r * min(b - a, 63 * a) * 128 * b
    denominator = a * (r + 64) * a * (128 * b + pressure)
    return numerator // denominator


def contributions(work, prices):
    ins = work["instructions"] * prices["instructions"]
    pressure = work["pressure_x128"] * prices["pressure_x128"]
    blocks, pairs = work["blocks"], work["branch_pairs"]
    require(0 <= pairs <= blocks, "inconsistent branch samples")
    branch = pressure * pairs // blocks if blocks else 0
    return prices["launch"], ins, branch, pressure - branch, sparse_ticks(work, ins)


def terms(raw_ns, launch, ins, branch, pressure, sparse, *, ticks):
    rest = raw_ns * ticks - launch - ins - branch - pressure
    require(rest >= 0, "negative residual charge")
    return launch, ins, branch, pressure, rest, sparse


class Clock(NamedTuple):
    launch_ppm: int
    instruction_ppm: int
    branch_ppm: int
    pressure_ppm: int
    rest_ppm: int
    sparse_ppm: int

    def project(self, *sample, ticks):
        charges = terms(*sample, ticks=ticks)
        amount = sum(a * b for a, b in zip(self, charges, strict=True))
        unit = ticks * worker_clock.PPM
        return (amount + unit - 1) // unit

    def __call__(self, raw_ns, work, frozen):
        return self.project(raw_ns, *contributions(work, frozen["prices"]), ticks=frozen["ticks_per_ns"])


# These six values were frozen before collecting the prospective worker runs.
SPARSE = Clock(1_581_672, 2_063_451, 832_886, 1_237_249, 1_063_620, 158_257)


def cases(group):
    """Retain both compiler methods or neither. Repeats never inform calibration."""
    result = []
    for pair in projection.pairs(group):
        for key in pair:
            rows = group["observed"][key]
            first = []
            for cpu, row in zip(worker.CPUS, rows, strict=True):
                sample = group["samples"][*key, cpu][0]
                require(cpu == row["cpu"] and sample[0] == row["installed"], "different first worker sample")
                first.append(terms(*sample, ticks=model.TICKS))
            x = [(a + b) / (2 * model.TICKS) for a, b in zip(*first, strict=True)]
            y = sum(r["target_x2"] for r in rows) / 4
            require(y > 0, "nonpositive native time")
            result.append((x, y))
    require(result, "no completed method pairs")
    return result


def fit(batches):
    """Robust log-time and log-ratio fit with one common set of nonnegative prices."""
    import numpy as np

    batches = list(batches)
    require(batches and all(rows and len(rows) % 2 == 0 for rows in batches), "unpaired calibration data")
    count = sum(map(len, batches))
    x, y = zip(*(case for batch in batches for case in batch), strict=True)
    design, target = np.array(x), np.log(y)
    # The total weight of a batch grows as the square root of its size.
    weights = np.array([sqrt(count / (len(batches) * len(batch))) for batch in batches for _ in batch])
    prior = np.array([1., 1., 1., 1., 1., 0.])
    prices = prior.copy()
    for _ in range(16):
        ns = design @ prices
        require(np.all(ns > 0), "nonpositive predicted time")
        residual = np.log(ns) - target
        derivative = design / ns[:, None]
        gap = residual[::2] - residual[1::2]
        change = derivative[::2] - derivative[1::2]
        w = weights / np.sqrt(1 + (residual / .25) ** 2)
        paired = 2 * weights[::2] / np.sqrt(1 + (gap / .25) ** 2)
        hessian = ((derivative.T * w) @ derivative + (change.T * paired) @ change + np.eye(len(prior)))
        gradient = derivative.T @ (residual * w) + change.T @ (gap * paired) + prices - prior
        delta = np.minimum(prices, np.linalg.solve(hessian, gradient))
        prices -= delta
        if np.max(np.abs(delta)) < 1e-6:
            break
    return Clock(*(round(float(x) * worker_clock.PPM) for x in prices))


def calibrate(groups):
    startup.disjoint(groups.values())
    data = {key: cases(group) for key, group in groups.items()}
    return fit(data.values()), {k: fit(v for key, v in data.items() if key != k) for k in data}


def align(groups, measured, frozen):
    """Give each model the identical validated first reports, repeats and native votes."""
    old, cost = projection.installed_groups(groups, measured, frozen, client=model.R1_CLIENT)
    new, same = projection.installed_groups(groups, measured, frozen, client=model.R1_CLIENT,
                                            contributions=contributions)
    require(cost == same, "different meter costs")
    return old, new, cost


def compare(old, new, previous, candidate):
    clocks = {k: (previous[k][0], candidate[k]) for k in new}
    return trial_v15r1.compare(old, new, clocks, clients=("worker", "sparse"), previous_clocks=previous)


def transfer(groups, measured, frozen):
    old, new, cost = align(groups, measured, frozen)
    result = compare(old, new, dict.fromkeys(groups, package.FROZEN_CLOCKS), dict.fromkeys(groups, SPARSE))
    return dict(cost=cost, **result)


def score():
    frozen = model.read_model()
    history = projection.history(frozen)
    _, previous = projection.calibrate(history, frozen)
    seen, measured = set(), {cpu: [] for cpu in worker.CPUS}
    for batch in trial_installed.GROUPS:
        for cpu in worker.CPUS:
            data = trial_v15r1.read(batch, cpu)
            measured[cpu].extend(trial_v15r1.checked(data, batch, cpu, seen))
    old, new, cost = align(history, measured, frozen)
    full, omitted = calibrate(new)
    require(full == SPARSE, "different sparse clock")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, client=model.R1_CLIENT,
                clock=full._asdict(), folds={k: c._asdict() for k, c in omitted.items()}, cost=cost,
                cross_validation=compare(old, new, previous, omitted),
                frozen=compare(old, new, dict.fromkeys(new, package.FROZEN_CLOCKS), dict.fromkeys(new, full)))


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
