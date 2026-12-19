"""One Aonohako estimate per pair against two native timing boundaries.

The paired reference solver set historical deadlines. Use its eight
ample runs per boot, not the deadlines. Compare standalone wait4
references separately. Nine estimates have both kinds of evidence.
"""
from statistics import median

from . import anchor_reference as reference, default_model as model, transfer_replay, worker_replay


ARCHIVE = model.HERE / "anchor-replay.json.gz"
REPEATS = (model.HERE / "anchor-repeat.json.gz", model.HERE / "anchor-third.json.gz")
REQUESTS = "148eed343e0fdb5760ffb43d3e7fb01e92dc3632860c0333ac1c880bb13669bb"


def compatible(targets, pct):
    """Can one integer ns prediction satisfy every doubled median?"""
    lower = -(-(100 - pct) * max(targets) // 200)
    upper = (100 + pct) * min(targets) // 200
    return lower <= upper


def comparison(specs, estimates, *keys):
    pairs = []
    for spec, ns in zip(specs, estimates, strict=True):
        if all(k in spec for k in keys):
            targets = [model.native.twice_median(t) for k in keys for t in spec[k]]
            pairs.append((spec["case"], ns, targets))
    # Preserve the worse error per pair, including half-ns reference medians.
    errors = [100 * max(abs(2 * ns - t) / t for t in targets) for _, ns, targets in pairs]
    result = dict(pairs=len(pairs), within_pct={}, possible_pct={},
                  median_worst_error_pct=round(median(errors), 4), max_error_pct=round(max(errors), 4))
    for pct in (10, 20, 30):
        result["within_pct"][str(pct)] = sum(transfer_replay.within_both(ns, t, pct) for _, ns, t in pairs)
        result["possible_pct"][str(pct)] = sum(compatible(t, pct) for _, _, t in pairs)
    result["misses_30pct"] = [name for name, ns, t in pairs if not transfer_replay.within_both(ns, t, 30)]
    return result


def timing_boundaries(specs):
    """Count strict separation only if *all* native readings agree."""
    ratios = []
    above = below = 0
    for row in specs:
        if "worker_ns" in row and "wait4_ns" in row:
            worker, standalone = ([t for boot in row[key] for t in boot] for key in ("worker_ns", "wait4_ns"))
            above += min(worker) > max(standalone)
            below += max(worker) < min(standalone)
            ratios.append(model.native.twice_median(worker) / model.native.twice_median(standalone))
    return dict(pairs=len(ratios), worker_higher=above, worker_lower=below,
                worker_over_standalone=[round(f(ratios), 4) for f in (min, median, max)])


def score(data, *repeats):
    specs, frozen, estimates = worker_replay.reference_estimates(data, repeats, reference, REQUESTS)
    cases = {row["case"]: dict(estimated_ns=list(series), **{k: row[k] for k in ("wait4_ns", "worker_ns") if k in row})
             for row, series in zip(specs, zip(*estimates, strict=True), strict=True)}
    first = {name: comparison(specs, estimates[0], *keys) for name, keys in (
        ("worker", ("worker_ns",)), ("standalone", ("wait4_ns",)), ("both", ("worker_ns", "wait4_ns")))}
    return dict(authority="diagnostic_only", pairs=len(specs), model_sha256=model.fingerprint(frozen),
                reference_sha256=reference.REFERENCE, requests_sha256=REQUESTS, host=data["meta"], cases=cases,
                first=first, timing_boundaries=timing_boundaries(specs), runs=len(estimates),
                max_change_pct=round(100 * max((max(x) - min(x)) / x[0] for x in zip(*estimates, strict=True)), 5))


if __name__ == "__main__":
    worker_replay.reference_cli(__doc__, ARCHIVE, reference, REQUESTS, score)
