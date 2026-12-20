"""Compare the installed clock with native deadline decisions on two decision tree layouts."""
import argparse
import json

from . import (default_model as model, trial_package, trial_projection, trial_v15r1 as installed,
               trial_worker, worker_clock)


def measurements(groups=installed.BRANCHES):
    """Keep both CPU orders and validate the full schedule before exposing a report."""
    native, reports = [], []
    measured = {cpu: [] for cpu in trial_worker.CPUS}
    for key, cpu, data, rows in installed.captures(groups):
        if key in installed.NATIVE:
            native.append(data)
        else:
            measured[cpu].extend(rows)
            reports.extend(row["result"]["work_measurement"] for row in data["rows"])
    return native, measured, reports


def paired(groups=installed.BRANCHES):
    native, measured, _ = measurements(groups)
    batch = installed.TRANSFERS[groups[0]]
    frozen = model.read_model()
    source = trial_package.direct_group(native, frozen, batch=batch)
    results, cost = trial_projection.installed_groups(
        {batch.prefix: source}, measured, frozen, client=model.R1_CLIENT)
    return results[batch.prefix], cost


def score():
    group, cost = paired()
    result = trial_projection.evaluate([(group, trial_package.FROZEN_CLOCKS)], "installed")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                server=installed.SERVER, client=model.R1_CLIENT, registration=installed.LAYOUTS.registration,
                model_sha256=model.FROZEN_SHA256, clock=worker_clock.WORKER._asdict(), cost=cost,
                native_launches=sum(len(votes) for cell in group["cells"].values() for votes in cell.values()),
                **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", action="store_true", help="emit the verified installed reports as JSONL")
    if parser.parse_args().reports:
        for report in measurements()[2]:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
