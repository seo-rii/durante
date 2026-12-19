"""A different dynamic-connectivity solver on four familiar inputs.

Use the first ordinary worker run for prediction. The other runs measure
repeatability. Only the original single-boot wait4 samples supply native
times. No request was judged with the hypothetical 64 ms limit.
"""
from itertools import combinations
from statistics import median

from . import default_model as model, revision, snapshot_reference as reference, worker_replay
from collect import require


ARCHIVE = model.HERE / "snapshot-replay.json.gz"
REPEATS = (model.HERE / "snapshot-repeat.json.gz", model.HERE / "snapshot-third.json.gz")
REQUESTS = "07d0db58a01afe5dee138e3abbe22f644661ddf0b7977a80e1b3a011caddbdc8"
LIMIT_NS = 64_000_000


def compare(rows, estimates):
    times = [r["gce_samples_ns"] for r in rows]
    require(all(max(x) <= LIMIT_NS for x in times), "expected only native finishes")
    errors = [abs(ns - median(x)) for ns, x in zip(estimates, times, strict=True)]
    # A tie in the estimates cannot establish a strict order. Allow
    # comparisons only where the native sample ranges are disjoint.
    ordered = [(a, b) for i, j in combinations(range(len(rows)), 2)
               for a, b in ((i, j), (j, i)) if max(times[a]) < min(times[b])]
    return dict(n=len(rows), ordered=len(ordered), correct=sum(estimates[i] < estimates[j] for i, j in ordered),
                within_pct={str(p): sum(100 * e <= p * median(t) for e, t in zip(errors, times, strict=True))
                            for p in (10, 20, 30)},
                hypothetical_64ms_false_timeouts=sum(ns > LIMIT_NS for ns in estimates))


def score(data, *repeats):
    specs, frozen, estimates = worker_replay.reference_estimates(data, repeats, reference, REQUESTS)
    cases = {row["case"]: dict(wait4_ns=row["gce_samples_ns"], median_ns=median(row["gce_samples_ns"]),
                               estimated_ns=list(series))
             for row, series in zip(specs, zip(*estimates, strict=True), strict=True)}
    return dict(authority="diagnostic_only", boots=1, model_sha256=model.fingerprint(frozen),
                reference_sha256=reference.REFERENCE, requests_sha256=REQUESTS, host=data["meta"], cases=cases,
                first=compare(specs, estimates[0]), runs=len(estimates),
                max_change_pct=round(100 * max((max(x) - min(x)) / x[0] for x in zip(*estimates, strict=True)), 5))


def main():
    worker_replay.reference_cli(__doc__, ARCHIVE, reference, REQUESTS, score)


if __name__ == "__main__":
    main()
