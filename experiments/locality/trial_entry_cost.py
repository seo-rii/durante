"""Compare one entry change at a time with its own paired control."""
import argparse
from collections import defaultdict
from dataclasses import replace
import json

import numpy as np

from . import (default_model as model, trial_checked_pairs, trial_counters, trial_entry as entry, trial_gather_pairs,
               trial_indexed_pairs, trial_saved_update as saved, trial_terminal_pairs)
from collect import require


PIN = "3b8147007c1b875d300b0072fe99fa6ebb0bce980b74bf104c547a20da998118"
LOOKUP_PIN = "43e26d7fbbc64b83150977d303447f329f1e68630f17e1dba82515e430d8fcce"
STREAM_PIN = "906fd214745f663341e0aede1b6163c60e44e93c880bc8f4b5fd506718c83624"
WRITES_PIN = "7b9c423282f46ce0b493451ffbc429f1151e63532c4f2a6f3e89749a91f6cd95"
PLT_RECORDINGS = {
    "updates": ("plt-cost.json.gz", "3206cc4bf31e3d6079ac3eea9c81095a51188727bb1de39edf4565897ad081ce"),
    "reuse": ("plt-reuse-cost.json.gz", "d180d1b52efdb25562094f3f57488c48181df04f3b808f196b5f23ed8f9b8b13"),
}
PANEL = saved.PANELS["updates"]
CANDIDATES = {
    "gpr": "3606a222a0363e49fef7a9a7473992e8a2fe58137578bcaeb235e9aad62bf4cd",
    "byte": "e093a46dc8bdce5fe188f9f72c15f00fb08426714ead0564cc8cef8e100f343f",
    "publish": "7ee4a7064215f9d7d792fa71952c6c81064eff23ffa73f719339bb37c160100b",
}
CLIENTS = {name: dict(base=saved.CLIENTS["plus"], plus=digest) for name, digest in CANDIDATES.items()}
LOOKUP = {
    "lookup": dict(base=trial_gather_pairs.CLIENTS["plus"],
                   plus="3567103f020c4b405c443c2fb802f9dd61a82eedab9fe9230ea797e9568cae4d"),
}
STREAM = {
    "stream": dict(base=trial_indexed_pairs.CLIENTS["plus"],
                   plus="72066a95f342e6c406216051424aaa1a5ab3fe9cfa169138d4b6ba25326d4195"),
}
STREAM_CPUS = (4, 6)
WRITES = {
    "writes": dict(base=trial_checked_pairs.CLIENTS["plus"],
                   plus="44669661fa914f1e0a9b4473bba759eb8196a2b6a603a5e1167241219f8ac009"),
}
PLT = {
    "plt": dict(base=trial_terminal_pairs.CLIENTS["plus"],
                plus="5247238b9fbf920125ec477b7578cf15344c47db9b43650c3264f58f03fbeef1"),
}
DRAWS = 10_000
SEED = 0


def checked_rounds(rounds, panel, specs, frozen, hosts, seen):
    """Bind both repetitions to the given schedule, sharing host and duplicate checks."""
    require(isinstance(rounds, list) and len(rounds) == 2, "expected two entry cost rounds")
    result = []
    for captures in rounds:
        require(isinstance(captures, list) and len(captures) == len(panel.cpus), "missing entry cost CPU")
        groups = {}
        for cpu, run in zip(panel.cpus, captures, strict=True):
            require(isinstance(run, dict) and isinstance(run.get("meta"), dict)
                    and isinstance(run.get("rows"), list), "invalid entry cost recording")
            groups[cpu] = entry.checked(run, cpu, specs, frozen, panel)
            hosts.add((run["meta"]["machine"], run["meta"]["kernel"]))
            # Include all timer fields. Equal counters or CPU times alone
            # are expected when the same case runs more than once.
            for row in run["rows"]:
                digest = model.fingerprint(row)
                require(digest not in seen, "duplicate entry cost observation")
                seen.add(digest)
        result.append(groups)
    return result


def checked_groups(data, study, keys, clients, cpus):
    """Combine disjoint four-build schedules in the same round and CPU positions."""
    require(len(keys) == 2 and len(set(keys)) == 2 and len(cpus) == 2 and len(set(cpus)) == 2
            and isinstance(data, dict) and data.keys() == set(keys), "different paired cost schedules")
    frozen, hosts, seen = model.read_model(), set(), set()
    combined = [{cpu: {} for cpu in cpus} for _ in range(2)]
    groups = {}
    for key in keys:
        panel = replace(study.PANELS[key], clients=clients, cpus=cpus)
        specs = study.cases(key)
        require(panel.native_each_side == 4 and len(specs) == 64, "different paired cost controls")
        groups[key] = checked_rounds(data[key], panel, specs, frozen, hosts, seen)
        for total, batch in zip(combined, groups[key], strict=True):
            for cpu in cpus:
                require(total[cpu].keys().isdisjoint(batch[cpu]), "duplicate paired cost case")
                total[cpu].update(batch[cpu])
    require(len(hosts) == 1 and len(seen) == 6144, "different paired cost coverage")
    return dict(groups, overall=combined)


def grouped_cost(rounds, clients, cpus):
    """Report each round, both rounds and the same cases grouped by native CPU time."""
    reports = {}
    for key, runs in rounds.items():
        report = {name: summarize(batch, clients, cpus=cpus, breakdown=True)
                  for name, batch in (("first", runs[:1]), ("second", runs[1:]), ("combined", runs))}
        report["combined"]["native_bands"] = native_bands(runs, cpus)
        reports[key] = report
    return reports


def grouped_report(rounds, study, keys, clients, cpus):
    """Report the two schedules validated together by checked_groups."""
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                model_sha256=model.FROZEN_SHA256, clients=clients, cpus=cpus, cases=128,
                registrations={key: study.PANELS[key].registration for key in keys},
                metered_launches=2048, native_controls=4096, deadlines_ms=[1 << bit for bit in range(12)],
                bootstrap=dict(draws=DRAWS, seed=SEED), comparisons=grouped_cost(rounds, clients, cpus))


def checked(data, *, pairs=CLIENTS, cpus=PANEL.cpus, cohort="updates"):
    """Validate two independent CPU pairs for every candidate before pooling them."""
    require(isinstance(data, dict) and data.keys() == pairs.keys(), "different entry cost studies")
    specs, frozen = saved.cases(cohort), model.read_model()
    results, hosts, seen = {}, set(), set()
    for name, clients in pairs.items():
        panel = replace(saved.PANELS[cohort], clients=clients, cpus=cpus)
        results[name] = checked_rounds(data[name], panel, specs, frozen, hosts, seen)
    require(len(hosts) == 1, "different entry cost hosts")
    return len(specs), results


def interval(groups):
    """Resample whole cases, keeping every repetition and both clients together."""
    rows = [[sum(row["cpu_ns"] for row in groups[name][arm]) for arm in ("base", "plus")]
            for name in sorted(groups)]
    require(rows and max(map(max, rows)) * len(rows) <= np.iinfo(np.int64).max,
            "invalid bootstrap CPU totals")
    values = np.asarray(rows, dtype=np.int64)
    indices = np.random.default_rng(SEED).integers(len(rows), size=(DRAWS, len(rows)))
    draws = values[indices].sum(axis=1)
    return np.quantile(draws[:, 1] / draws[:, 0], (0.025, 0.975)).tolist()


def paired(groups, *, breakdown=False):
    cost = entry.cost(groups)
    fields = ("cpu_ns", "user_us", "system_us") if breakdown else ("cpu_ns",)
    times = {field: {arm: total[field] for arm, total in cost["total"].items()} for field in fields}
    return dict(**times, total=cost["ratio"], median=cost["median"], won=cost["faster"], count=cost["cases"])


def summarize(rounds, clients, *, cpus=PANEL.cpus, breakdown=False):
    """Keep adjacent comparisons and repeat noise within each original capture."""
    totals = defaultdict(lambda: defaultdict(list))
    cores, between, within = {}, [], []
    for cpu in cpus:
        local = defaultdict(lambda: defaultdict(list))
        for groups in rounds:
            for name, runs in groups[cpu].items():
                # The native brackets are controls and do not enter either cost.
                for arm in clients:
                    local[name][arm].extend(runs[arm])
                    totals[name][arm].extend(runs[arm])
                    within.append(tuple(runs[arm]))
                between.extend(zip(runs["base"], runs["plus"], strict=True))
        cores[cpu] = dict(paired(local, breakdown=breakdown), interval=interval(local))
    overall, bounds = paired(totals, breakdown=breakdown), interval(totals)
    changes = entry.differences(between)
    accepted = (all(core["total"] <= 0.99 for core in cores.values())
                and overall["median"] < 1 and bounds[1] < 1 and not changes["different_decisions"])
    return dict(clients=clients, overall=overall, cores=cores, interval=bounds, between=changes,
                within=entry.differences(within), accepted=accepted)


def native_bands(rounds, cpus):
    """Classify a case once using all native controls, independently of either client."""
    bands = defaultdict(dict)
    totals = defaultdict(int)
    counts = defaultdict(int)
    for name in rounds[0][cpus[0]]:
        samples = [groups[cpu][name] for groups in rounds for cpu in cpus]
        native = [ns for group in samples for ns in group["native"]]
        require(len(native) == 8 * len(samples) and all(type(ns) is int and ns > 0 for ns in native),
                "invalid native brackets")
        band = "up_to_4_ms" if sum(native) <= 4_000_000 * len(native) else "over_4_ms"
        bands[band][name] = {arm: [row for group in samples for row in group[arm]] for arm in ("base", "plus")}
        totals[band] += sum(native)
        counts[band] += len(native)
    result = {}
    for band, cases in bands.items():
        cost = paired(cases, breakdown=True)
        # Four native observations per metered observation of each client.
        result[band] = dict(**cost, native_cpu_ns=totals[band], native_runs=counts[band],
                            over_native={k: 4 * v / totals[band] for k, v in cost["cpu_ns"].items()},
                            interval=interval(cases))
    return result


def score(*, lookup=False, stream=False, writes=False, no_plt=None, breakdown=False):
    # The two rounds have the same protocol. The archive digest binds their order.
    require(sum((lookup, stream, writes, no_plt is not None)) <= 1, "select a single paired recording")
    require(no_plt is None or no_plt in PLT_RECORDINGS, "unknown PLT comparison")
    cohort = no_plt or "updates"
    if no_plt:
        filename, pin = PLT_RECORDINGS[cohort]
        pairs, cpus = PLT, (4, 6)
    elif writes:
        filename, pin, pairs, cpus = "writes-cost.json.gz", WRITES_PIN, WRITES, (4, 6)
    elif stream:
        filename, pin, pairs, cpus = "stream-cost.json.gz", STREAM_PIN, STREAM, STREAM_CPUS
    elif lookup:
        filename, pin, pairs, cpus = "lookup-cost.json.gz", LOOKUP_PIN, LOOKUP, PANEL.cpus
    else:
        filename, pin, pairs, cpus = "entry-cost.json.gz", PIN, CLIENTS, PANEL.cpus
    cases, studies = checked(trial_counters.pinned(filename, pin), pairs=pairs, cpus=cpus, cohort=cohort)
    comparisons = {}
    for name, rounds in studies.items():
        clients = pairs[name]
        comparisons[name] = {
            label: summarize(selected, clients, cpus=cpus, breakdown=breakdown)
            for label, selected in (("first", rounds[:1]), ("second", rounds[1:]), ("combined", rounds))
        }
        if no_plt:
            comparisons[name]["combined"]["native_bands"] = native_bands(rounds, cpus)
    blocks = cases * len(cpus) * 2 * len(studies)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                registration=saved.PANELS[cohort].registration,
                model_sha256=model.FROZEN_SHA256, cpus=cpus, cases=cases,
                metered_launches=4 * blocks, native_controls=2 * PANEL.native_each_side * blocks,
                deadlines_ms=[1 << bit for bit in range(12)], bootstrap=dict(draws=DRAWS, seed=SEED),
                comparisons=comparisons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    recording = parser.add_mutually_exclusive_group()
    recording.add_argument("--lookup", action="store_true", help="replay the boundary decoder comparison")
    recording.add_argument("--stream", action="store_true", help="replay the self-loop successor comparison")
    recording.add_argument("--writes", action="store_true", help="replay the store checkpoint planning comparison")
    recording.add_argument("--no-plt", choices=PLT_RECORDINGS, help="compare a build using -fno-plt")
    parser.add_argument("--breakdown", action="store_true", help="also give user and system time in microseconds")
    print(json.dumps(score(**vars(parser.parse_args())), indent=2, allow_nan=False))
