"""Measure the effect of run directory length on ordinary worker estimates."""
from collections import defaultdict
import json
import random
from statistics import median

from collect import require, uint
from . import default_model as model, limit_stability, revision, worker_replay

ARCHIVE = model.HERE / "workspace-paths.json.gz"
# Alternate one high-spread case and its control. This order is for
# sampling only. Neither the path nor the order enters the estimator.
INDICES = [55, 59, 68, 86, 84, 219, 122, 25, 154, 152, 156, 162]
REQUESTS = "da4d8f6a8f79fd669d84af4f8578339021f5f36605eedddfb5e40b521d9983bd"
SCHEDULE = (("/work/worker", 5, 32), ("/work/workr", 7, 16), ("/work/work", 5, 16))


def order(turns):
    for turn in range(turns):
        positions = list(range(len(INDICES)))
        random.Random(20261215 + turn).shuffle(positions)
        for pos in positions:
            yield turn, pos


def run_width(root, digits):
    # The collector retains the two suffix lengths and no directory names.
    require(type(digits) is list and len(digits) == 1 and type(digits[0]) is list
            and len(digits[0]) == 2 and all(0 < uint(n, "suffix length", 10) for n in digits[0]),
            "expected one run directory and one measurement directory")
    return len(root + "/aonohako-run-") + digits[0][0]


def span(values):
    return round(100 * (max(values) - min(values)) / median(values), 5)


def score(data):
    require(set(data) == {k for k, _, _ in SCHEDULE}, "different workspace schedule")
    prior = revision.read(worker_replay.ARCHIVE)
    worker_replay.check_header(prior)
    hashes = [prior["rows"][i]["request_sha256"] for i in INDICES]
    require(model.fingerprint(hashes) == REQUESTS, "different workspace selection")
    specs = limit_stability.references() + limit_stability.references(additional=True)
    frozen = model.read_model()
    seen = set()
    values = {i: defaultdict(list) for i in INDICES}
    for root, cpu, turns in SCHEDULE:
        batch = data[root]
        require(set(batch) == {"meta", "indices", "rows"} and batch["meta"]["cpu"] == cpu
                and batch["indices"] == INDICES and all(type(i) is int for i in batch["indices"]),
                "different host or input indices")
        schedule = list(order(turns))
        receipts = [row["receipt"] for row in batch["rows"]]
        worker_replay.check_header(dict(meta=batch["meta"], rows=receipts), count=len(schedule),
                                   requests=model.fingerprint([hashes[p] for _, p in schedule]))
        chosen = [specs[INDICES[p]] for _, p in schedule]
        runs = worker_replay.checked_receipts(chosen, receipts, frozen, seen)
        for row, (turn, pos), work in zip(batch["rows"], schedule, runs, strict=True):
            require(set(row) == {"receipt", "pos", "turn", "digits"}
                    and uint(row["pos"], "position") == pos and uint(row["turn"], "turn") == turn,
                    "wrong workspace trial")
            width = run_width(root, row["digits"])
            estimate = model.estimate_ns(model.features(work), frozen)
            values[INDICES[pos]][width].append((estimate, work["instructions"]))

    details = []
    for i, widths in values.items():
        medians = {n: median(ins for _, ins in rows) for n, rows in widths.items()}
        require(34 in medians and 36 in medians, "missing directory length comparison")
        estimates = [ns for rows in widths.values() for ns, _ in rows]
        details.append(dict(case=specs[i]["case"], launches=len(estimates), span_pct=span(estimates),
                            counts={str(n): len(rows) for n, rows in sorted(widths.items())},
                            instructions_36_minus_34=medians[36] - medians[34],
                            same_width_max_pct=max(span([ns for ns, _ in rows]) for rows in widths.values())))
    return dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen), requests_sha256=REQUESTS,
                launches=len(seen), max_pct=max(c["span_pct"] for c in details),
                same_width_max_pct=max(c["same_width_max_pct"] for c in details), cases=details)


if __name__ == "__main__":
    print(json.dumps(score(revision.read(ARCHIVE)), indent=2, allow_nan=False))
