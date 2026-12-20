"""Export diagnostic arithmetic vectors for Aonohako's Go tests."""
import argparse
import json
import sys

from . import (default_model as model, device_candidates, fp_units_clock, int_units, phase_replay,
               revision, sapphire_pair, trial_replay, worker_clock)
from collect import require

FIELDS = ("instructions", "locality", "activity", "rep_locality",
          "movs_bytes", "stos_bytes", "movs_entries", "stos_entries")


def vector(name, row, frozen):
    # Only quantities used in the shared calculation. A direct run has
    # neither a worker installation identity nor a measurement contract.
    counts = {k: row[k] for k in FIELDS}
    work = model.features(dict(row, arm="v15"))
    ns = model.estimate_ns(work, frozen)
    require(row.get("estimate_ns", ns) == ns, "different direct estimate")
    result = dict(case=name, expected_ns=ns, **counts)
    if name.startswith(("dispatch/", "rows/", "entry/", "origins/")):
        result["expected_worker_ns"] = worker_clock.WORKER(ns, work, frozen)
    return result


def pinned(filename, expected):
    data = revision.read(model.HERE / filename)
    require(model.fingerprint(data) == expected, "different counter archive")
    return data


def paired(name):
    if name == "dispatch":
        from . import dispatches, trial_dispatch as study
        key, control = "dispatches", dispatches.STUDY
    elif name == "short":
        from . import trial_short as study
        key, control = "page_marks", study.MARKS
    else:
        from . import page_marks, trial_indexed as study
        key, control = "page_marks", page_marks.STUDY
    controls = pinned(control.archive.name, control.digest)
    for cpu, run in zip(trial_replay.trial.CPUS, controls, strict=True):
        panels = study.read(cpu)
        require(key not in panels, "repeated assembly control")
        for label, panel in {**panels, key: run}.items():
            require(panel["meta"]["clients"] == study.CLIENTS and panel["meta"]["cpu"] == cpu,
                    "different paired counter source")
            yield f"paired/{cpu}/{label}", [row for row in panel["rows"] if row["arm"] != "native"]
    if name == "dispatch":
        require(all(s.clients["plus"] == study.CLIENTS["plus"] for s in trial_replay.UNSEEN.values()),
                "different Dispatch transfer")
        yield from transfers(study.CLIENTS["plus"], trial_replay.UNSEEN)


def transfers(client, studies):
    for key, study in studies.items():
        if study.clients["plus"] != client:
            continue
        data = pinned(study.archive.name, study.digest)
        for cpu, run in zip(trial_replay.trial.CPUS, data, strict=True):
            require(run["meta"]["clients"] == study.clients and run["meta"]["cpu"] == cpu,
                    "different transfer counter source")
            rows = [r for r in run["rows"] if r["arm"] in study.clients]
            require(len(rows) == 4 * len(list(study.labels())), "missing transfer counters")
            yield f"transfer/{cpu}/{key}", rows


def batches(name):
    if name in ("entry", "origins"):
        from . import trial_entry
        panel, read = trial_entry.ENTRY, trial_entry.read
        if name == "origins":
            from . import trial_origins
            panel, read = trial_origins.PANEL, trial_origins.read
        frozen = model.read_model()
        specs = trial_entry.cases()
        for cpu in panel.cpus:
            data = read(cpu)
            trial_entry.checked(data, cpu, specs, frozen, panel)
            yield f"paired/{cpu}", data["rows"]
        if name == "entry":
            return
        from . import row_origins, trial_automaton
        controls = row_origins.cases()
        for cpu in row_origins.PANEL.cpus:
            data = row_origins.read(cpu)
            row_origins.checked(data, cpu, controls, frozen)
            yield f"controls/{cpu}", [r for r in data["rows"] if r["arm"] != "native"]
        transfer = trial_automaton.cases()
        for cpu in trial_automaton.PANEL.cpus:
            data = trial_automaton.read(cpu)
            trial_entry.checked(data, cpu, transfer, frozen, trial_automaton.PANEL)
            yield f"transfer/{cpu}", [r for r in data["rows"] if r["arm"] != "native"]
        return
    if name == "rows":
        from . import copied_rows, trial_rows as study
        frozen = model.read_model()
        control = copied_rows.STUDY
        controls = pinned(control.archive.name, control.digest)
        for cpu, extra in zip(trial_replay.trial.CPUS, controls, strict=True):
            panels = study.read(cpu)
            require("copied_rows" not in panels and control.clients == study.CLIENTS, "different row control")
            panels["copied_rows"] = extra
            for label, panel in (*study.studies(), ("copied_rows", control)):
                run = panels[label]
                panel.checked(run, cpu, panel.plan(), frozen)
                yield f"paired/{cpu}/{label}", [row for row in run["rows"] if row["arm"] != "native"]
        return
    if name in ("indexed", "short", "dispatch"):
        yield from paired(name)
        return
    client, cases, historical = device_candidates.PINS[name]
    campaigns = {c.candidate: c for c in (
        phase_replay.PHASE, phase_replay.ARITHMETIC, phase_replay.FEEDBACK,
        phase_replay.ROTATION, phase_replay.TRAFFIC, phase_replay.FOOTPRINT, phase_replay.OVERLAP,
        phase_replay.DEPTH, phase_replay.CURSORS, phase_replay.RESIDENT,
        phase_replay.RECURRENCE, phase_replay.TRAVERSAL, phase_replay.LAYOUT, phase_replay.ADDRESS,
        phase_replay.BRANCHES, phase_replay.WRITEBACK)}
    if client in campaigns:
        for cpu in trial_replay.trial.CPUS:
            for key, run in phase_replay.read(cpu, campaigns[client]).items():
                # A refreshed native reference carries no Durante counters.
                yield f"replay/{cpu}/{key}", [r for r in run["rows"] if r["arm"] != "native"]
    else:
        filename, digest = trial_replay.ARCHIVES[client]
        for cpu, studies in zip(trial_replay.trial.CPUS, pinned(filename, digest), strict=True):
            for study, panel in studies.items():
                yield f"replay/{cpu}/{study}", panel["metered"]["rows"]
    if client == trial_replay.trial.PHASE:
        # Exclude the earlier pilot stored alongside these two binaries.
        steps = pinned("phase-steps.json.gz", phase_replay.STEP_DIGEST)
        for arm in ("control", "phase"):
            yield f"steps/{arm}", [row for k, row in steps.items() if k.startswith(arm + "/")]
    studies = (trial_replay.TRANSFER | trial_replay.EXTENSION | phase_replay.CONTROLS
               | trial_replay.HOLDOUT | trial_replay.ARITHMETIC | trial_replay.SEQUENCES | trial_replay.SUSTAINED
               | trial_replay.COMPLEXITY | trial_replay.THRESHOLDS | trial_replay.AFFINE | trial_replay.ACCESS | phase_replay.SYSTEM
               | trial_replay.TRANSFERS | phase_replay.DISPERSION | trial_replay.ARRAYS | phase_replay.PROBES
               | trial_replay.RECORDS | phase_replay.CHAINS | trial_replay.ROUTES | phase_replay.POINTERS
               | trial_replay.QUERIES | trial_replay.LINEAGE | phase_replay.SUBSETS
               | trial_replay.STRINGS | phase_replay.TRANSITIONS
               | trial_replay.SEARCHES | trial_replay.WORKLOADS | phase_replay.GUARDS
               | trial_replay.SCANS | trial_replay.STRUCTURES | trial_replay.GRIDS
               | trial_replay.CHALLENGES | phase_replay.PATTERNS | trial_replay.ARRANGEMENTS | trial_replay.DENSITY
               | {"fp_units": fp_units_clock.STUDY, "int_units": int_units.STUDY})
    yield from transfers(client, studies)
    if name in sapphire_pair.CAPTURES:
        expected_client, path, digest = sapphire_pair.CAPTURES[name]
        require(expected_client == client, "different long client")
        data = pinned(path.name, digest)
        sapphire_pair.score(data, name)
        yield "long", [dict(item["reading"], arm=item["client"], estimate_ns=item["estimate_ns"])
                       for item in data["rows"]]
    yield "cases", pinned(f"{name}-cases.json.gz", cases)["rows"]
    for index, batch in enumerate(pinned(f"{name}-historical.json.gz", historical)["rows"]):
        for arm in ("base", "plus"):
            yield f"historical/{index}/{arm}", batch[arm]


def export(name, stream):
    frozen = model.read_model()
    count = 0
    for source, rows in batches(name):
        for i, row in enumerate(rows):
            label = f"{name}/{source}/{i}/{row['arm']}/{row['case']}"
            data = vector(label, row, frozen)
            print(json.dumps(data, separators=(",", ":"), allow_nan=False), file=stream)
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=(*device_candidates.PINS, "indexed", "short", "dispatch",
                                               "rows", "entry", "origins"))
    args = parser.parse_args()
    print(f"{export(args.candidate, sys.stdout)} counter vectors", file=sys.stderr)


if __name__ == "__main__":
    main()
