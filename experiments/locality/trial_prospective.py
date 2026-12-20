"""Test the two frozen worker clocks on new programs without recalibration."""
import argparse
import json

from . import (default_model as model, trial_dispatch, trial_installed, trial_package as package,
               trial_projection, trial_sparse, trial_startup as startup, trial_v15r1 as installed,
               trial_worker as worker, worker_clock)
from collect import require


BATCHES = dict(prospective=installed.FRESH, unseen=package.BATCH)


def registrations():
    """Check every build before excluding non-inline inputs from the worker schedule."""
    problems, binaries = set(), set()
    for batch in (*trial_dispatch.BATCHES.values(), *BATCHES.values()):
        require(problems.isdisjoint(batch.studies), "repeated problem")
        problems.update(batch.studies)
        for study in batch.studies.values():
            for spec in study.plan()["builds"].values():
                require(spec["binary"] not in binaries, "repeated executable")
                binaries.add(spec["binary"])
    return dict(problems=len(problems), executables=len(binaries))


def measurements(*, history=False):
    """Use both CPUs' full native schedules, matching each report to its own batch."""
    groups = (*installed.PROSPECTIVE, *installed.LATER)
    if history:
        groups += tuple(trial_installed.GROUPS)
    native = {k: [] for k in BATCHES}
    measured = {k: {cpu: [] for cpu in worker.CPUS} for k in (*BATCHES, "history")}
    for group, cpu, data, rows in installed.captures(groups):
        batch = installed.TRANSFERS.get(group)
        key = batch.prefix if batch else "history"
        if group in installed.NATIVE:
            native[key].append(data)
        else:
            measured[key][cpu].extend(rows)
    frozen = model.read_model()
    sources = {k: package.direct_group(native[k], frozen, batch=batch) for k, batch in BATCHES.items()}
    if history:
        sources.update(trial_projection.history(frozen))
    startup.disjoint(sources.values())
    return sources, measured, frozen


def score():
    checked = registrations()
    sources, measured, frozen = measurements()
    # Give each cohort a separate denominator. The first three problems
    # had known results when we chose the candidate.
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                server=installed.SERVER, client=model.R1_CLIENT, model_sha256=model.FROZEN_SHA256,
                worker=worker_clock.WORKER._asdict(), sparse=trial_sparse.SPARSE._asdict(),
                registrations=checked, **{key: trial_sparse.transfer({key: sources[key]}, measured[key], frozen)
                                           for key in BATCHES})


def viewer_groups():
    """The viewer always uses the two full clocks. History is labelled as calibration data."""
    registrations()
    sources, measured, frozen = measurements(history=True)
    archive = {cpu: [r for runs in measured.values() for r in runs[cpu]] for cpu in worker.CPUS}
    old, new, _ = trial_sparse.align(sources, archive, frozen)
    package.with_contrasts(old, sources)
    return {key: dict(group, candidate_samples=new[key]["samples"]) for key, group in old.items()}


def reports():
    """Validate votes and both passes before exposing the first report."""
    registrations()
    streams = list(installed.captures(installed.PROSPECTIVE))
    for group, _, data, _ in streams:
        if group not in installed.NATIVE:
            for row in data["rows"]:
                yield row["result"]["work_measurement"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", action="store_true", help="emit the checked prospective reports as JSONL")
    args = parser.parse_args()
    if args.reports:
        for report in reports():
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
