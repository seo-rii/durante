"""Recheck one experimental library on the same cases with two different paired controls."""
import argparse
from collections import defaultdict
from dataclasses import replace
import json

from . import (default_model as model, trial_entry as entry, trial_native_cost, trial_ready_results as ready,
               trial_saved_score,
               trial_terminal_pairs as previous, trial_terminal_results as terminal,
               trial_uniform_pairs as clients)
from collect import require


def earlier():
    """Recover the experimental readings in CPU and within-CPU launch order."""
    require(clients.CLIENTS == dict(base=model.R1_CLIENT, plus=previous.CLIENTS["plus"])
            and clients.READY == tuple(previous.PANELS), "different common clients")
    frozen = model.read_model()
    readings = {}
    for key, panel in previous.PANELS.items():
        require(panel.cpus == (4, 6) and clients.PANELS[key] == replace(panel, clients=clients.CLIENTS),
                "different repeated access schedule")
        specs = previous.cases(key)
        batch = {spec["name"]: [] for spec in specs}
        for cpu in panel.cpus:
            run = entry.checked(previous.read(key, cpu), cpu, specs, frozen, panel)
            for name, values in batch.items():
                values.extend(item["worker_ns"] for item in run[name]["plus"])
        ready.extend(readings, batch)
    require(len(readings) == 384, "incomplete repeated access schedules")
    return readings


def repeat(before, after, limits):
    """Check all predictions, including split runs and cells with no native consensus."""
    changed = terminal.differences(before, after)
    require(limits and len(set(limits)) == len(limits) and all(type(ms) is int and ms > 0 for ms in limits),
            "invalid repeated deadlines")
    builds = defaultdict(list)
    for name in sorted(before):
        program, build, _ = name.split("/", 2)
        builds[program + "/" + build].append(name)

    def decisions(groups):
        differences = []
        for name, cases in groups.items():
            def predictions(observations):
                return list(map(max, zip(*(observations[n] for n in cases), strict=True)))

            first, second = predictions(before), predictions(after)
            for ms in limits:
                left = [ns > ms * 1_000_000 for ns in first]
                right = [ns > ms * 1_000_000 for ns in second]
                if left != right:
                    differences.append(dict(case=name, ms=ms, before=left, after=right))
        return dict(cells=len(groups) * len(limits), changes=differences)

    return dict(cases=len(before), estimates=changed, input_limits=decisions({n: [n] for n in sorted(before)}),
                submissions=decisions(builds))


def score():
    meta, panels = terminal.recordings(clients)
    old = earlier()
    new = panels["original"][0]["readings"]["plus"]
    limits = sorted(ms for group in meta["deadlines_ms"].values() for ms in group)
    return dict(**terminal.evaluate(clients, meta, panels), repeated_client=repeat(old, new, limits))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    historical = parser.add_mutually_exclusive_group()
    historical.add_argument("--history", action="store_true", help="replay all 75 earlier worker problems")
    historical.add_argument("--history-cost", action="store_true", help="check matched historical native costs")
    args = parser.parse_args(argv)
    if args.history:
        result = trial_saved_score.score(source=clients)
    elif args.history_cost:
        result = trial_native_cost.score(clients)
    else:
        result = score()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
