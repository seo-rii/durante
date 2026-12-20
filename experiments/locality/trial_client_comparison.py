"""Match the same input and submission limits across clients or clock projections."""
from collections import defaultdict
from collections.abc import Collection
from fractions import Fraction

from . import (default_model as model, device_metrics, device_votes as votes, trial_entry as entry,
               trial_ranking, trial_submissions, trial_worker, worker_clock)
from collect import require

CLIENTS = ("installed", "base", "plus")
WORKER_CPUS = trial_worker.CPUS
VOTERS = {f"cpu{cpu}" for cpu in WORKER_CPUS}


def collect(batches, panel, specs, reader, frozen):
    """Align by problem, label, executable, input and expected stdout before using either report."""
    require(set(panel.clients) == {"base", "plus"} and len(panel.cpus) == len(set(panel.cpus)) == 2,
            "different comparison protocol")
    limits, targets = entry.references(specs, groups=batches.values())
    readings = {arm: {} for arm in CLIENTS}
    native, names = {}, defaultdict(set)
    for label, batch in batches.items():
        trial_ranking.build_grid(batch["specs"])
        for index, spec in enumerate(batch["specs"]):
            problem, case = spec["problem"], spec["label"]
            name = problem + "/" + case
            require(name in targets and name not in readings["installed"], "unmatched worker case")
            names[label].add(name)
            pair = []
            for cpu in WORKER_CPUS:
                samples = batch["samples"][problem, case, cpu]
                require(len(samples) == 2, "missing installed repeat")
                pair.extend(worker_clock.WORKER.project(*s, ticks=model.TICKS) for s in samples)
            readings["installed"][name] = pair
            for ms in batch["deadlines"]:
                cell = batch["cells"][index, ms]
                native[name, ms] = cell
    require(native.keys() == limits.keys() and readings["installed"].keys() == targets.keys(),
            "incomplete deadline grid")
    hosts = set()
    for cpu in panel.cpus:
        capture = reader(cpu)
        hosts.add((capture["meta"]["machine"], capture["meta"]["kernel"]))
        runs = entry.checked(capture, cpu, specs, frozen, panel)
        for arm in panel.clients:
            for name in targets:
                readings[arm].setdefault(name, []).extend(r["worker_ns"] for r in runs[name][arm])
    require(len(hosts) == 1, "different capture hosts")
    return names, targets, readings, native


def _check_clients(clients, reference):
    require(isinstance(clients, Collection) and not isinstance(clients, str) and len(clients) >= 2
            and all(isinstance(k, str) and k.strip() and k != "native" for k in clients)
            and len(set(clients)) == len(clients), "invalid or duplicate comparison clients")
    require(isinstance(reference, str) and reference in clients, "unknown comparison reference")


def decisions(items, *, clients=CLIENTS, reference="plus"):
    """Compare the first run on each CPU and separately count unanimous four-run changes."""
    _check_clients(clients, reference)
    first = {k: [[], []] for k in ("native", *clients)}
    full = {k: [0] * 5 for k in clients}
    errors = {k: defaultdict(lambda: dict(missed_timeouts=0, false_timeouts=0)) for k in clients}
    changes = {k: dict(corrected=[], regressed=[]) for k in clients if k != reference}
    split = 0
    for ident, ms, cells, peaks in items:
        require(peaks.keys() == full.keys() and all(len(row) == 4 for row in peaks.values()),
                "missing prediction or unexpected client")
        answer = trial_submissions.reference(cells)
        if answer is None:
            split += 1
            continue
        for i, cpu in enumerate(WORKER_CPUS):
            timeout = any(cell[f"cpu{cpu}"][0] == votes.TLE for cell in cells)
            first["native"][i].append((answer, votes.TLE if timeout else votes.AC))
        counts = {}
        for arm in clients:
            values = [votes.TLE if ns > ms * 1_000_000 else votes.AC for ns in peaks[arm]]
            for i in range(2):
                first[arm][i].append((answer, values[2 * i]))
            counts[arm] = values.count(answer)
            full[arm][counts[arm]] += 1
            if counts[arm] == 0:
                problem = ident.split("/", 1)[0]
                kind = "missed_timeouts" if answer == votes.TLE else "false_timeouts"
                errors[arm][problem][kind] += 1
        for arm, outcomes in changes.items():
            if abs(counts[arm] - counts[reference]) == 4:
                key = "corrected" if counts[reference] == 4 else "regressed"
                outcomes[key].append(dict(case=ident, ms=ms, native=answer))
    stable = {
        arm: dict(problems=len(rows), missed_timeouts=sum(r["missed_timeouts"] for r in rows.values()),
                  false_timeouts=sum(r["false_timeouts"] for r in rows.values()), by_problem=dict(sorted(rows.items())))
        for arm, rows in errors.items()
    }
    return {"excluded": split, "first": {k: list(map(votes.tally, v)) for k, v in first.items()},
            "correct_out_of_four": full, f"changes_to_{reference}": changes, "stable_errors": stable}


def summarize(names, targets, readings, native, *, clients=CLIENTS, reference="plus"):
    """Pool four held-out native times. Score the larger error of the two first estimates."""
    _check_clients(clients, reference)
    require(names and names <= targets.keys() and readings.keys() == set(clients)
            and names <= {name for name, _ in native}, "missing aligned inputs")
    require(all(type(targets[n]) is int and targets[n] > 0 for n in names), "invalid native duration")
    deadlines = defaultdict(set)
    for (name, ms), cell in native.items():
        if name not in names:
            continue
        require(type(ms) is int and ms > 0, "invalid deadline")
        require(cell.keys() == VOTERS and all(
            isinstance(row, (list, tuple)) and len(row) == 3 and all(v in (votes.AC, votes.TLE) for v in row)
            for row in cell.values()), "invalid native votes")
        deadlines[name].add(ms)
    # Different campaigns use different limits. Every build and input of one
    # problem must still be present at every limit used for that problem.
    grids = {}
    for name, limits in deadlines.items():
        require(grids.setdefault(name.split("/", 1)[0], limits) == limits, "different deadline grid")
    times = {}
    for arm, predictions in readings.items():
        factors = {}
        for name in sorted(names):
            require(name in predictions, "missing prediction")
            row = predictions[name]
            require(len(row) == 4 and all(type(n) is int and n > 0 for n in row), "invalid reading")
            factors[name] = max(device_metrics.factor(Fraction(4 * t, targets[name]), 1) for t in row[::2])
        times[arm] = dict(**device_metrics.spread(factors.values()), worst_case=max(factors, key=factors.get))
    cases, programs = [], defaultdict(list)
    for (name, ms), cell in sorted(native.items()):
        if name not in names:
            continue
        estimates = {arm: rows[name] for arm, rows in readings.items()}
        cases.append((name, ms, [cell], estimates))
        problem, build, _ = name.split("/", 2)
        programs[problem + "/" + build, ms].append((cell, estimates))
    submissions = []
    for (program, ms), runs in programs.items():
        # Each independent submission uses the same pass index across its inputs.
        peaks = {arm: list(map(max, zip(*(e[arm] for _, e in runs), strict=True))) for arm in clients}
        submissions.append((program, ms, [cell for cell, _ in runs], peaks))
    return dict(cases=len(names), timings=times,
                input_limits=decisions(cases, clients=clients, reference=reference),
                submissions=decisions(submissions, clients=clients, reference=reference))
