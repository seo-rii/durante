"""Replay direct v15 candidates on the same programs as archived Milan measurements."""
from fractions import Fraction
import json
from statistics import median

from . import default_model as model, long_worker, refit_check, revision, transfer_replay, walk_measure, worker_replay
from collect import require, uint


ARCHIVE = model.HERE / "device-historical.json.gz"
DIGEST = "156b8491e40bb0118d801cb46a22efd2853ab860ec9b91c80ed65e7ee68f20ce"
REGISTRATION = "6f22db38d7c4dbc5bbc3f90c2fd998be7923ee29f8b1685feb8013fb3bb65be8"
WORKER = "a0ce6bf80b8572d382950003d0505011945dea256272119dbfa96da702f14c9f"
DEADLINES = 255
# Keep single-boot references separate from the two-boot comparisons.
GROUPS = (("seeded", 160, 1), ("order_relaxation_radix", 14, 2), ("known_binaries", 3, 1),
          ("second", 35, 2), ("third", 187, 2))
COUNT = DEADLINES + sum(n for _, n, _ in GROUPS)
FIELDS = {"case", *revision.OBSERVED, *model.native.REP_FIELDS}


def references(prices):
    """Reconstruct the capture order and the actual archived worker comparator."""
    runs, seeds = refit_check.worker_inputs(prices)
    transfer = [row for _, _, group in transfer_replay.registered() for row in group]
    registered = runs[0] + seeds + transfer
    require(len(registered) == len({r["case"] for r in registered}) == COUNT
            and len({(r["binary_sha256"], r["input_sha256"]) for r in registered}) == COUNT
            and model.fingerprint(registered) == REGISTRATION, "different historical registration")

    # The last 239 registration rows contain earlier direct measurements.
    # Replace those counters with the worker's own verified reports.
    capture = revision.read(transfer_replay.ARCHIVE)
    transfer_replay.check_samples(capture.pop("radix_samples"))
    measured, = worker_replay.checked_runs(transfer, [capture], prices, count=transfer_replay.COUNT,
                                           requests=transfer_replay.REQUESTS)
    worker = runs[0] + seeds + measured
    require(model.fingerprint(worker) == WORKER, "different historical worker")
    return worker


def checked(data, prices, expected_altered_sha, cpu):
    clients = dict(base=walk_measure.CONTROL, plus=expected_altered_sha)
    meta = dict(cpu=[uint(cpu, "CPU")], clients=clients, driver=prices["engine"]["drrun"], registration=REGISTRATION,
                model=model.FROZEN_SHA256, max_capture=8 << 20)
    require(long_worker.valid_digest(expected_altered_sha) and isinstance(data, dict)
            and set(data) == {"meta", "rows"} and model.exact_object(data["meta"], meta)
            and type(data["meta"]["cpu"][0]) is int
            and isinstance(data["rows"], list) and len(data["rows"]) == 2, "different direct campaign")
    worker = references(prices)
    seen = set()
    for batch in data["rows"]:
        require(isinstance(batch, dict) and batch.keys() == clients.keys(), "different client arms")
        for rows in batch.values():
            require(isinstance(rows, list) and len(rows) == COUNT, "incomplete pass")
            # Both passes were saved by registration index, even when launched in reverse.
            for original, row in zip(worker, rows, strict=True):
                require(isinstance(row, dict) and row.keys() == FIELDS and original["case"] == row["case"]
                        and isinstance(row["activity"], dict) and row["activity"].get("version") == 2
                        and uint(row["cpu_ns"], "CPU time") % 1000 == 0, "different case, order or measurement")
                model.features(row)
                digest = model.fingerprint(row)
                require(digest not in seen, "reused direct measurement")
                seen.add(digest)
    return worker


def accuracy(worker, estimates):
    """Count inclusive 30% hits on the registered primary and peer boots."""
    result, passed = {}, {}
    start = DEADLINES
    for label, n, boots in GROUPS:
        counts = [0] * boots
        hits = 0
        worst = None
        for i in range(start, start + n):
            row, ns = worker[i], estimates[i]
            targets = [model.native.twice_median(row[key]) for key in ("gce_samples_ns", "peer_samples_ns")
                       if key in row]
            require(len(targets) == boots, "missing or unexpected native boot")
            passed[row["case"]] = transfer_replay.within_both(ns, targets, 30)
            hits += passed[row["case"]]
            for j, t in enumerate(targets):
                counts[j] += transfer_replay.within_both(ns, [t], 30)
                gap = Fraction(abs(2 * ns - t), t)
                if worst is None or gap > worst[0]:
                    worst = gap, dict(case=row["case"], boot=j + 1, estimate_ns=ns, twice_native_ns=t)
        result[label] = dict(n=n, per_boot=counts, within_30pct=hits, worst=worst[1])
        start += n
    return result, passed


def drift(worker, earlier, later):
    """Use the earlier estimate as denominator. Do not pool the two passes."""
    delta = [Fraction(y - x, x) for x, y in zip(earlier, later, strict=True)]
    i = max(range(len(delta)), key=lambda j: abs(delta[j]))
    return dict(changed=sum(bool(x) for x in delta), over_one_pct=sum(abs(x) * 100 > 1 for x in delta),
                largest=dict(case=worker[i]["case"], before_ns=earlier[i], after_ns=later[i]))


def score(data, expected_altered_sha=walk_measure.COMBINED, *, cpu=3):
    """Structural checks and scoring for a development run. Only registered_score pins the observations."""
    prices = model.read_model()
    worker = checked(data, prices, expected_altered_sha, cpu)

    def estimate(rows):
        return [model.estimate_ns(model.features(row), prices) for row in rows]

    previous = estimate(worker)
    groups, baseline = accuracy(worker, previous)
    result = dict(authority="diagnostic_only", meta=data["meta"], launches=4 * COUNT,
                  worker=dict(limits=refit_check.deadlines(worker[:DEADLINES], prices), groups=groups),
                  direct=[], repeat={})
    estimates = []
    ratios = []
    for batch in data["rows"]:
        run = {arm: estimate(rows) for arm, rows in batch.items()}
        estimates.append(run)
        scores = {}
        for arm, rows in batch.items():
            # The deadline scorer needs the registered native votes. All
            # measured fields have already been required on the direct side.
            labeled = [old | row for old, row in zip(worker[:DEADLINES], rows[:DEADLINES], strict=True)]
            groups, passed = accuracy(worker, run[arm])
            scores[arm] = dict(limits=refit_check.deadlines(labeled, prices), groups=groups,
                               changed_30pct=[case for case in passed if passed[case] != baseline[case]],
                               cpu_ns=sum(r["cpu_ns"] for r in rows), wall_ns=sum(r["wall_ns"] for r in rows))
        scores["drift"] = drift(worker, run["base"], run["plus"])
        result["direct"].append(scores)
        ratios.extend(Fraction(b["cpu_ns"], a["cpu_ns"]) for a, b in zip(batch["base"], batch["plus"], strict=True))
    for arm in ("base", "plus"):
        result["repeat"][arm] = drift(worker, estimates[0][arm], estimates[1][arm])
    total = {arm: sum(s[arm]["cpu_ns"] for s in result["direct"]) for arm in ("base", "plus")}
    result["cost"] = dict(cpu_ns=total, pairs=len(ratios), slower=sum(x > 1 for x in ratios),
                          median_ratio=float(median(ratios)), total_ratio=total["plus"] / total["base"])
    return result


def registered_score():
    data = revision.read(ARCHIVE)
    require(model.fingerprint(data) == DIGEST, "different historical measurements")
    return score(data)


if __name__ == "__main__":
    print(json.dumps(registered_score(), indent=2, allow_nan=False))
