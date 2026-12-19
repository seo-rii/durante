"""Retrospective coverage bounds for the 187 paired Milan transfers.

The maximum varies only one common nonnegative launch charge. The separate
forced-miss bound allows *all* prices to vary. Neither returns any prices.
"""
from collections import Counter
from itertools import accumulate

from . import default_model as model, monotone_bounds, revision, transfer, transfer_replay, worker_replay
from collect import require


# Ordered cases, twice the two native medians and every priced unit on
# the direct and worker routes. Each registration also pins all readings.
PANEL = "6941652309af2143ec97420b064b3cfe92b47a92f84097885a5edea1fe7d4e3f"


def _stats(records, prices, pct):
    launch = prices["launch"]
    events = Counter()
    feasible = []
    frozen = over = under = zero = over_at_zero = under_at_zero = launch_alone_over = 0
    for case, medians, units in records:
        # The unrounded charge in ns must lie in (lower, upper]. A tie
        # with either integer tolerance endpoint after rounding passes.
        lower = ((100 - pct) * max(medians) + 199) // 200 - 1
        upper = (100 + pct) * min(medians) // 200
        if lower < upper:
            feasible.append((case, units, lower, upper))

        # Subtract the other 21 terms *before* rounding. In integer ticks
        # the permissible launch prices form a closed interval [lo, hi].
        rest = sum(count * prices[k] for k, count in units.items() if k != "launch")
        lo = lower * model.TICKS + 1 - rest
        hi = upper * model.TICKS - rest
        frozen += lo <= launch <= hi
        over += launch > hi
        under += launch < lo
        zero += lo <= 0 <= hi
        over_at_zero += hi < 0
        under_at_zero += lo > 0
        launch_alone_over += launch > upper * model.TICKS
        if max(0, lo) <= hi:
            events[max(0, lo)] += 1
            events[hi + 1] -= 1

    # The largest overlap is attainable for this group and tolerance.
    # Incompatible medians force a miss even without a pricing rule.
    # Count them once, outside the pairwise nonnegative-price conflicts.
    maximum = max(accumulate(events[t] for t in sorted(events)), default=0)
    incompatible = len(records) - len(feasible)
    forced = incompatible + model.native.charge_conflicts(feasible)["forced_misses"]
    return dict(frozen=frozen, maximum=maximum, over=over, under=under, zero=zero,
                over_at_zero=over_at_zero, under_at_zero=under_at_zero, launch_alone_over=launch_alone_over,
                no_common_estimate=incompatible, all_prices_forced_misses=forced)


def verify(data=None, *, decisions=()):
    """Validate the worker request order, then inspect only the last four panels."""
    if data is None:
        data = revision.read(transfer_replay.ARCHIVE)
    frozen = model.read_model()
    prices = {**frozen["prices"], **frozen["rep_prices"]}
    worker_replay.check_header(dict(meta=data["meta"], rows=data["rows"]),
                               count=transfer_replay.COUNT, requests=transfer_replay.REQUESTS)
    direct = [row for panel in transfer_replay.THIRD
              for row in transfer.validated_rows(panel, revision.read(panel.ARCHIVE))]
    replies = data["rows"][-len(direct):]
    require(len(direct) == len({r["sse_sha256"] for r in replies}) == 187, "different launch cohort")
    worker = [worker_replay.checked_work(spec, reply, frozen)
              for spec, reply in zip(direct, replies, strict=True)]

    def record(row):
        medians = tuple(model.native.twice_median(row[k]) for k in ("gce_samples_ns", "peer_samples_ns"))
        terms = model.features(row)
        return row["case"], medians, {k: model.priced_units(terms, k) for k in prices}

    routes = dict(direct=list(map(record, direct)), worker=list(map(record, worker)))
    require(model.fingerprint(list(routes.values())) == PANEL, "different launch evidence")

    def summary(records):
        return dict(n=len(records), **{str(pct): _stats(records, prices, pct) for pct in (10, 20, 30)})

    # Keep first-boot membership fixed across routes, boots and tolerances.
    result = {route: dict(all=summary(rows), below_10ms=summary([r for r in rows if r[1][0] < 20_000_000]))
              for route, rows in routes.items()}
    # Group by how the original CPU interval was measured. Each route
    # sees the same split. These are ceilings with the labels visible.
    boundaries = [transfer_replay.launch_boundary(row) for row in direct]
    archives = ("wait4 with setarch", "wait4 direct exec")
    require(set(boundaries) == set(archives), "unknown launch boundary")
    for route, rows in routes.items():
        result[route]["by_native_launch"] = {
            name: summary([row for row, key in zip(rows, boundaries, strict=True) if key == name])
            for name in archives}
    # All registered sample counts are odd. Use the same rounded worker
    # prediction as the public estimator and the original, unrounded labels.
    require(all(a % 2 == b % 2 == 0 for _, (a, b), _ in routes["worker"]), "fractional transfer median")
    timing = [(case, model.estimate_ns(model.features(row), frozen), a // 2, b // 2)
              for (case, (a, b), _), row in zip(routes["worker"], worker, strict=True)]
    result["worker"]["monotone"] = monotone_bounds.timing(timing, decisions)
    return result
