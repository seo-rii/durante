"""Compare both native recordings of a deadline grid with the same frozen predictions."""
from collections import defaultdict
import json

from . import (default_model as model, trial_candidate, trial_client_comparison as comparison,
               trial_compute_pairs as study, trial_counters, trial_entry, trial_submissions, trial_update_score,
               trial_v15r1 as worker, trial_window_repeat, trial_window_results as windows)
from .device_votes import TLE
from collect import require


PINS = {
    0: "087dc2afb6f50ba84a47ec7c995b3846c594dd63dd37d4dbf92bc31af798bd1c",
    2: "1f00c1016ef342b195d09fa1e27691aea1e9bb8c2c034f6a2f1b01b0a7d53e26",
}


REUSE_PINS = {
    0: "35945222a03354ed8faab617923cec850dedceb6956be5085ef6a7157434113c",
    2: "c204e765c322c294b748e6b0028206e3b1fa15cce618bccaaf0e0ac421823c80",
}


def read(cpu):
    require(type(cpu) is int and cpu in PINS, "unregistered compute repeat CPU")
    return trial_counters.pinned(f"compute-repeat-cpu{cpu}.json.gz", PINS[cpu])


def read_reuse(cpu):
    require(type(cpu) is int and cpu in REUSE_PINS, "unregistered reuse repeat CPU")
    return trial_counters.pinned(f"reuse-repeat-cpu{cpu}.json.gz", REUSE_PINS[cpu])


def repeated(*, pair=worker.COMPUTE, reader=None):
    """Check the original and new receipts together, including both streams of the original worker."""
    native, metered = pair
    require(native in worker.NATIVE and metered not in worker.NATIVE
            and worker.TRANSFERS[native] is worker.TRANSFERS.get(metered), "different worker schedules")
    seen = set()
    for kind in (native, metered):
        for cpu in comparison.WORKER_CPUS:
            worker.checked(worker.read(kind, cpu), kind, cpu, seen)
    captures = []
    for cpu in comparison.WORKER_CPUS:
        data = (read if reader is None else reader)(cpu)
        worker.checked(data, native, cpu, seen)
        captures.append(data)
    return references(worker.TRANSFERS[native], captures)


def references(batch, captures):
    """Use a verified native repeat from one server and drop the two timing baselines."""
    # A timeout at the largest limit is still a vote. Retain the
    # control positions so that a missing time cannot shift a baseline.
    group = trial_entry.server_group(batch, captures, include_censored=True)
    votes = {(group["specs"][i]["case"], ms): cell for (i, ms), cell in group["cells"].items()}
    controls = {p + "/" + label: [t for runs in pair for t in runs[1:]]
                for (p, label), pair in group["finishes"].items()}
    return votes, controls


def evaluate(readings, first, second, *, clients=comparison.CLIENTS, reference="plus"):
    """Test the same input across recordings before combining inputs into submissions."""
    pooled = trial_window_repeat.combine(first, second)
    require(readings.keys() == set(clients)
            and all(values.keys() == first[1].keys() for values in readings.values()),
            "different compute inputs")
    builds = defaultdict(list)
    for name, ms in sorted(first[0]):
        problem, build, _ = name.split("/", 2)
        builds[problem + "/" + build, ms].append(name)
    rows = {}
    for (program, ms), names in builds.items():
        peaks = {arm: list(map(max, zip(*(values[n] for n in names), strict=True)))
                 for arm, values in readings.items()}
        rows[program, ms] = dict(program=program, ms=ms, peaks_ns=peaks,
                                 timeouts=[n for n in names if trial_submissions.reference([pooled[0][n, ms]]) == TLE])
    reports = {}
    for phase, (votes, _) in (("original", first), ("repeat", second), ("pooled", pooled)):
        inputs = [(name, ms, [cell], {arm: values[name] for arm, values in readings.items()})
                  for (name, ms), cell in sorted(votes.items())]
        submissions = []
        for (program, ms), names in builds.items():
            row = rows[program, ms]
            cells = [votes[name, ms] for name in names]
            submissions.append((program, ms, cells, row["peaks_ns"]))
            row[phase] = trial_submissions.reference(cells)
        reports[phase] = dict(
            input_limits=comparison.decisions(inputs, clients=clients, reference=reference),
            submissions=comparison.decisions(submissions, clients=clients, reference=reference))
    return dict(rows=list(rows.values()), results=reports)


def score(*, source=study, pair=worker.COMPUTE, reader=None):
    frozen = model.read_model()
    second = repeated(pair=pair, reader=reader)
    groups, _, _ = trial_candidate.acquire(frozen, [pair], history=False)
    _, data, _ = trial_update_score.collect(pair[1], groups, frozen, source=source)
    first = data["votes"], data["native"]
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, requests=worker.TRANSFERS[pair[1]].registration,
                clients=dict(installed=model.R1_CLIENT, **source.CLIENTS), native_launches=12 * len(first[0]),
                control_change=windows.drift(first[1].keys(), first[1], second[1]),
                **evaluate(data["readings"], first, second))


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
