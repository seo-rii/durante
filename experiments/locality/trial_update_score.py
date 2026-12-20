"""Compare the frozen scalar update clients on development inputs and two independent problems."""
from collections import defaultdict
import json

from . import (default_model as model, trial_candidate as candidate, trial_change_ratios,
               trial_entry as entry, trial_update_pairs as pairs, trial_v15r1 as worker, worker_clock)
from collect import require


def direct_cost(captures, cpus):
    """Use every metered launch in the checked captures, even for worker-ineligible inputs."""
    require(len(set(cpus)) == 2 and tuple(captures) == cpus, "different cost CPU order")
    combined = defaultdict(lambda: {"base": [], "plus": []})
    by_cpu = {}
    for cpu, capture in captures.items():
        require(capture["meta"]["cpu"] == cpu, "wrong cost CPU")
        groups = defaultdict(lambda: {"base": [], "plus": []})
        for row in capture["rows"]:
            if row["arm"] != "native":
                require(row["arm"] in entry.CLIENTS, "unexpected metered client")
                for table in (groups, combined):
                    table[row["case"]][row["arm"]].append(row)
        require(groups and all(len(v) == 2 for g in groups.values() for v in g.values()),
                "missing CPU repetitions")
        by_cpu[cpu] = entry.cost(groups)
    require(all(len(v) == 4 for g in combined.values() for v in g.values()), "missing metered runs")
    return dict(by_cpu=by_cpu, combined=entry.cost(combined))


def collect(key, groups, frozen, *, source=pairs):
    panel = source.PANELS[key]
    clients = dict(source.CLIENTS, plus=pairs.ADDRESS) if key == "address" else source.CLIENTS
    captures = {cpu: source.read(key, cpu) for cpu in panel.cpus}
    specs = source.cases(key)
    sets, targets, readings, votes, times = candidate.compare_panel(
        groups, panel, specs, captures, frozen, clients=clients)
    native = {problem + "/" + label: [v for run in cpus for v in run[1:]]
              for group in groups.values() for (problem, label), cpus in group["finishes"].items()}
    require(set().union(*sets.values()) == set(native) and {n: sum(v) for n, v in native.items()} == targets,
            "different paired update references")
    cost = direct_cost(captures, panel.cpus)
    require(cost["combined"]["cases"] == len(specs), "different direct sample count")
    matched = dict(targets=targets, readings=readings, votes=votes, times=times, native=native)
    direct = dict(clients=clients, registration=panel.registration, cpus=panel.cpus, cost=cost,
                  launches=sum(len(raw["rows"]) for raw in captures.values()))
    return sets, matched, direct


def summarize(names, *, targets, readings, votes, times, native):
    result = candidate.summarize(names, targets, readings, votes, times)
    result["methods"] = trial_change_ratios.summarize(names, native, readings)
    return result


def evaluate(source, controls, fresh):
    """Count shared worker evidence only once, preserving the order of each direct study."""
    frozen = model.read_model()
    schedules = list(dict.fromkeys(controls.values()))
    groups, cost, _ = candidate.acquire(frozen, schedules, history=False)
    require(fresh in groups and len(groups) == len(schedules), "different worker controls")
    panels, problems = {}, {}
    native_launches = sum(len(row) for g in groups.values() for cell in g["cells"].values() for row in cell.values())
    receipts = 4 * sum(len(g["specs"]) for g in groups.values())
    for key, (_, group) in controls.items():
        sets, data, direct = collect(key, {group: groups[group]}, frozen, source=source)
        names = sets[group]
        record = summarize(names, **data)
        require(record["cases"] == direct["cost"]["combined"]["cases"], "incomplete worker coverage")
        for arm in direct["clients"]:
            require(record["cost"]["metered_cpu_ns"][arm] == direct["cost"]["combined"]["total"][arm]["cpu_ns"],
                    "different metered CPU totals")
        examples = {n: dict(native=data["native"][n], **{k: v[n] for k, v in data["readings"].items()})
                    for n in sorted(names)}
        panels[key] = dict(summary=record, direct=direct, times_ns=examples)
        if group == fresh:
            for problem in worker.TRANSFERS[fresh].studies:
                problems[problem] = summarize({n for n in names if n.startswith(problem + "/")}, **data)
    require(receipts == cost["receipts"], "different installed run count")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clock=worker_clock.WORKER._asdict(), worker_cpus=candidate.WORKER_CPUS, installed=model.R1_CLIENT,
                server=worker.SERVER, checks=source.registrations(), requests=worker.TRANSFERS[fresh].registration,
                native_launches=native_launches, worker_receipts=receipts, panels=panels, new_problems=problems)


def score():
    controls = dict(address=worker.KEYSLOTS, motion=worker.KEYSLOTS, updates=worker.UPDATES)
    return evaluate(pairs, controls, "updates")


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
