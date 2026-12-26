"""Compare two pinned worker builds on identical input and deadline schedules."""
import argparse
from collections import Counter
import json

from . import (default_model as model, revision, trial_candidate as candidate,
               trial_deadline_conflicts as conflicts, trial_entry, trial_judge_grid as grid,
               trial_installed, trial_limits, trial_links_grid, trial_package as package,
               trial_submissions, trial_v15r1 as original)
from .device_votes import AC, TLE
from collect import require


SERVER = "3ac86fcc2f56422f81d31e40d4ac45f9e287da22a39df605d0fd3755329953f5"
PINS = {
    "links-grid-native": {
        0: "0525db47b98c7cc639edf9fff4e1621b800f192d0fc79cbf4f7655ab9a5ff416",
        2: "999a07294ed9ac5d7cab7cc7e82ca8ffc6a0fef9106b0ecfa6594f1cfc544de8",
    },
    "links-grid": {
        0: "52c3d848d9e843db332c006b12f41e468e5d8fd684c1d1a304ed324629465e69",
        2: "1d3e51705a0b25d216ec3c95df1a7c8c362d82d3c6397d421f7b6751aa55a939",
    },
    "reuse-native": {
        0: "3697ffee6d4dcaa88cf3eaab1bbd566e7d1155f6b59285c41f1c50c83916ebd6",
        2: "b7fab1fcdc3e779eb8fe2c2751e1e7217131f41835e771eb550fb65cf026f5e4",
    },
    "reuse": {
        0: "5c3b3fd25554299e456856467a9ae443014d673bf3ce88737cfca849eb0bf751",
        2: "c3d3437ea70e858ca32236f40bf350da00df1067444da482f452b4c3e409a964",
    },
}


def read(group, cpu):
    require(group in PINS and type(cpu) is int and cpu in PINS[group], "unregistered target-ready archive")
    data = revision.read(model.HERE / f"ready-{group}-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[group][cpu], "different target-ready archive")
    return data


def schedule(group, cpu):
    if group in original.REUSE:
        return original.schedule(group, cpu)
    require(group in trial_links_grid.GROUPS and type(cpu) is int and cpu in candidate.WORKER_CPUS,
            "unexpected target-ready schedule or CPU")
    specs = trial_limits.registered(trial_links_grid.BATCH)
    return specs if group == trial_links_grid.GROUPS[0] else trial_installed.alternating(cpu, specs)


def checked(data, group, cpu, seen):
    native = group in (original.REUSE[0], trial_links_grid.GROUPS[0])
    return package.validate_capture(data, schedule(group, cpu), cpu, seen, server=SERVER,
                                    client=model.R1_CLIENT, native=native)


def acquire(frozen, seen, *, ready):
    groups, sources, reports = recording(frozen, seen, ready=ready, pair=original.REUSE)
    return grid.collect(groups), sources, reports


def native_sources(data):
    return Counter(trial["receipt"]["result"]["cpu_accounting"]["selected_source"]
                   for row in data["rows"] for trial in row["trials"])


def recording(frozen, seen, *, ready, pair):
    """Use one server for both kinds of receipt, sharing only the duplicate check."""
    require(type(ready) is bool and (pair == original.REUSE or ready and pair == trial_links_grid.GROUPS),
            "unregistered build or worker schedules")
    batch = original.REUSE_SET if pair == original.REUSE else trial_links_grid.BATCH
    load, verify = (read, checked) if ready else (original.read, original.checked)
    native, measured, reports = [], {}, []
    sources = {"native": Counter(), "metered": Counter()}
    for group in pair:
        for cpu in candidate.WORKER_CPUS:
            data = load(group, cpu)
            rows = verify(data, group, cpu, seen)
            if group == pair[0]:
                native.append(data)
                sources["native"].update(native_sources(data))
            else:
                measured[cpu] = rows
                for row in data["rows"]:
                    result = row["result"]
                    sources["metered"][result["cpu_accounting"]["selected_source"]] += 1
                    reports.append(result["work_measurement"])
    source = trial_entry.server_group(batch, native)
    groups, cost, _ = candidate.project(frozen, {pair[1]: source}, measured)
    require(cost["receipts"] == len(reports), "unmatched ordinary receipts")
    return groups, sources, reports


def transitions(before, after):
    require(before.keys() == after.keys() and before, "different worker schedules")
    labels = {AC: "pass", TLE: "timeout", None: "mixed"}
    changes = Counter((a, after[k]) for k, a in before.items())
    return {name: {dest: changes[a, b] for b, dest in labels.items()} for a, name in labels.items()}


def compare(before, after):
    def decisions(data):
        cells = {k: trial_submissions.reference([v]) for k, v in data["votes"].items()}
        rows = conflicts.initial(set(data["native"]), dict(data, changed={}))
        verdicts, predictions = {}, {}
        for row in rows:
            key = row["program"], row["limit_ms"]
            verdicts[key] = row["native"]
            predictions[key] = [ns > key[1] * 1_000_000 for ns in row["peaks"]["worker"]]
        return cells, verdicts, predictions

    first, second = decisions(before), decisions(after)
    return dict(input_limits=transitions(first[0], second[0]), submissions=transitions(first[1], second[1]),
                submissions_with_changed_prediction=sum(first[2][k] != second[2][k] for k in first[2]))


def score():
    frozen, seen = model.read_model(), set()
    builds, grids = {}, []
    for name, server in (("original", original.SERVER), ("ready", SERVER)):
        data, sources, reports = acquire(frozen, seen, ready=name == "ready")
        grids.append(data)
        builds[name] = dict(server=server, sources=sources, native_launches=sum(sources["native"].values()),
                            worker_receipts=len(reports), summary=grid.summarize(data, set(original.REUSE_SET.studies)))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, client=model.R1_CLIENT,
                model_sha256=model.FROZEN_SHA256, unique_streams=len(seen), builds=builds,
                original_to_ready=compare(*grids))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = original.capture_arguments(parser, parser.add_mutually_exclusive_group(),
                                      (*original.REUSE, *trial_links_grid.GROUPS))
    if args.group:
        batch = trial_links_grid.BATCH if args.group in trial_links_grid.GROUPS else None
        original.capture(parser, args, verify=checked, batch=batch)
    elif args.reports:
        for report in acquire(model.read_model(), set(), ready=True)[2]:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
