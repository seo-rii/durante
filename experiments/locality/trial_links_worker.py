"""Check the two new native recordings and normal measurements on the same target-ready worker."""
import argparse
from collections import Counter
import json

from . import (default_model as model, trial_candidate, trial_compute_repeat as repeat, trial_counters,
               trial_judge_grid as grid, trial_links_grid as study, trial_ready as worker,
               trial_window_results as windows, worker_clock)
from collect import require


REPEAT = {
    0: "0ee7375c2bcf3f4540a4e11c4f50152951f586b6d0a2f11d7a01839a73f1e636",
    2: "7b3cf0d6e0681dec47e2c1f78c91547a8df70f1fae01f70367040c762057822f",
}


def read_repeat(cpu):
    require(type(cpu) is int and cpu in REPEAT, "unregistered links and grid repeat CPU")
    return trial_counters.pinned(f"links-grid-repeat-cpu{cpu}.json.gz", REPEAT[cpu])


def acquire(frozen):
    """Verify all six archives, sharing the duplicate check across both rounds and all CPUs."""
    seen = set()
    groups, sources, reports = worker.recording(frozen, seen, ready=True, pair=study.GROUPS)
    native = []
    sources["repeat"] = Counter()
    for cpu in trial_candidate.WORKER_CPUS:
        data = read_repeat(cpu)
        worker.checked(data, study.GROUPS[0], cpu, seen)
        native.append(data)
        sources["repeat"].update(worker.native_sources(data))
    second = repeat.references(study.BATCH, native)
    launches = sum(sum(sources[k].values()) for k in ("native", "repeat"))
    require(len(seen) == launches + len(reports) and launches == 12 * len(second[0]),
            "incomplete worker recordings")
    meta = dict(authority="diagnostic_only", trusted_verdict_eligible=False, server=worker.SERVER,
                installed=model.R1_CLIENT, model_sha256=model.FROZEN_SHA256, clock=worker_clock.WORKER._asdict(),
                requests=study.BATCH.registration, worker_cpus=trial_candidate.WORKER_CPUS,
                sources=sources, native_launches=launches, worker_receipts=len(reports), unique_streams=len(seen))
    return groups, second, reports, meta


def score():
    groups, second, _, meta = acquire(model.read_model())
    data = grid.collect(groups)
    first = data["votes"], data["native"]
    replay = repeat.evaluate(data["readings"], first, second, clients=grid.CLOCKS, reference="worker")
    original = grid.summarize(data, set(study.BATCH.studies))
    for unit in ("input_limits", "submissions"):
        require(original[unit] == replay["results"]["original"][unit], "inconsistent worker decisions")
    return dict(**meta, summary=original, control_change=windows.drift(first[1].keys(), first[1], second[1]),
                **replay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", action="store_true", help="export the 256 installed reports as JSON lines")
    if parser.parse_args().reports:
        for report in acquire(model.read_model())[2]:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
