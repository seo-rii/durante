"""Compare actual metering CPU time with native controls on the same host and CPU."""
import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import json
from statistics import median

from . import (default_model as model, trial_entry as entry, trial_gather_pairs,
               trial_indexed_baseline, trial_saved_update as saved, trial_tested_pairs)
from collect import require


ARMS = ("base", "plus")


def measurements(groups):
    """Use every run from two checked CPU orders, four native runs on each side of ABBA."""
    require(len(groups) == 2 and all(type(cpu) is int and cpu >= 0 for cpu in groups),
            "expected two cost CPUs")
    left, right = groups.values()
    require(isinstance(left, dict) and isinstance(right, dict) and left and left.keys() == right.keys(),
            "unmatched cost cases")
    cases = {}
    for name in left:
        totals = dict(before_ns=0, after_ns=0, base_ns=0, plus_ns=0)
        for readings in (left[name], right[name]):
            require(isinstance(readings, dict) and readings.keys() == {"native", *ARMS},
                    "missing comparison arm")
            control = readings["native"]
            require(isinstance(control, list) and len(control) == 8 and
                    all(type(ns) is int and ns > 0 for ns in control), "invalid native times")
            totals["before_ns"] += sum(control[:4])
            totals["after_ns"] += sum(control[4:])
            for arm in ARMS:
                rows = readings[arm]
                require(isinstance(rows, list) and len(rows) == 2 and
                        all(isinstance(r, dict) and type(r.get("cpu_ns")) is int and r["cpu_ns"] > 0
                            for r in rows), "invalid metered times")
                totals[arm + "_ns"] += sum(r["cpu_ns"] for r in rows)
        cases[name] = totals
    return cases


def breakdown(rows, report):
    """Account for user and system time separately, including all native launches."""
    counts, user, system = Counter(), Counter(), Counter()
    for arm, user_us, system_us in rows:
        require(arm in ("native", *ARMS) and type(user_us) is int and type(system_us) is int
                and min(user_us, system_us) >= 0 and user_us + system_us > 0, "invalid CPU components")
        counts[arm] += 1
        user[arm] += user_us * 1000
        system[arm] += system_us * 1000
    result = {}
    for arm in ("native", *ARMS):
        runs = report["native_runs"] if arm == "native" else report["runs_per_client"]
        ns = report["native_cpu_ns"] if arm == "native" else report["clients"][arm]["cpu_ns"]
        require(counts[arm] == runs and user[arm] + system[arm] == ns, "different CPU components")
        result[arm] = dict(user_ns=user[arm], system_ns=system[arm], system_fraction=system[arm] / ns,
                          user_ns_per_run=user[arm] / runs, system_ns_per_run=system[arm] / runs)
    return result


def summarize(cases):
    """Normalize unequal run counts before combining costs. A case has equal weight in the median."""
    require(cases and all(all(type(row.get(k)) is int and row[k] > 0
                              for k in ("before_ns", "after_ns", "base_ns", "plus_ns"))
                          for row in cases.values()), "missing CPU totals")
    n = len(cases)
    before = sum(r["before_ns"] for r in cases.values())
    after = sum(r["after_ns"] for r in cases.values())
    native = before + after
    clients = {}
    for arm in ARMS:
        key = arm + "_ns"
        cpu = sum(r[key] for r in cases.values())
        ratios = [4 * r[key] / (r["before_ns"] + r["after_ns"]) for r in cases.values()]
        clients[arm] = dict(cpu_ns=cpu, over_native=4 * cpu / native, median_case_ratio=median(ratios),
                            extra_ns_per_run=(4 * cpu - native) / (16 * n))
    return dict(cases=n, native_runs=16 * n, runs_per_client=4 * n, native_cpu_ns=native,
                after_over_before=after / before, clients=clients)


def compare(source, panels):
    """Leave schedules without native controls out of both sides of the ratio."""
    require(all(source.PANELS.get(k) == panel for k, panel in panels.items()),
            "different native control schedule")
    frozen = model.read_model()
    cases, skipped, schedules = {}, {}, {}
    components = defaultdict(list)
    bands, problems = defaultdict(dict), defaultdict(dict)
    hosts, orders = set(), set()
    for key, panel in panels.items():
        orders.add(panel.cpus)
        if not panel.native_each_side:
            skipped[key] = len(source.cases(key))
            continue
        require(panel.native_each_side == 4, "different native control width")
        specs = source.cases(key)
        groups = {}
        for cpu in panel.cpus:
            capture = source.read(key, cpu)
            groups[cpu] = entry.checked(capture, cpu, specs, frozen, panel)
            hosts.add((capture["meta"]["machine"], capture["meta"]["kernel"]))
            for r in capture["rows"]:
                components[r["case"]].append((r["arm"], r["user_us"], r["system_us"]))
        batch = measurements(groups)
        require(cases.keys().isdisjoint(batch), "duplicate native control case")
        schedules[key] = batch
        cases.update(batch)
        for name, row in batch.items():
            # Use the exact sum of all sixteen controls at the two boundaries.
            total = row["before_ns"] + row["after_ns"]
            band = "up_to_4_ms" if total <= 16 * 4_000_000 else (
                "over_4_to_16_ms" if total <= 16 * 16_000_000 else "over_16_ms")
            bands[band][name] = row
            problems[name.split("/", 1)[0]][name] = row
    require(len(hosts) == len(orders) == 1, "different native control hosts or CPUs")

    def report(subset):
        totals = summarize(subset)
        totals["cpu_components"] = breakdown((row for name in subset for row in components[name]), totals)
        return totals

    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=source.CLIENTS,
                model_sha256=model.FROZEN_SHA256, cpus=orders.pop(), without_controls=skipped,
                overall=report(cases), schedules={k: report(v) for k, v in schedules.items()},
                by_native_mean={k: report(v) for k, v in bands.items()},
                by_problem={k: report(v) for k, v in sorted(problems.items())})


def score(source=trial_indexed_baseline):
    """Only the original nine schedules contribute to the historical comparison."""
    panels = {key: replace(panel, cpus=source.PANELS[key].cpus, clients=source.CLIENTS)
              for key, panel in saved.PANELS.items()}
    report = compare(source, panels)
    require(report["without_controls"] == {"paired": 1964} and report["overall"]["cases"] == 416,
            "different native control coverage")
    return report


def ready_score(source):
    """Use the same installed and experimental libraries on all ten target-ready problems."""
    from . import trial_indexed_pairs, trial_reload_pairs

    previous = trial_indexed_pairs.PANELS | trial_reload_pairs.PANELS
    clients = dict(base=model.R1_CLIENT, plus=trial_reload_pairs.CLIENTS["plus"])
    require(tuple(source.PANELS) == tuple(previous) and source.CLIENTS == clients,
            "different target-ready groups or clients")
    panels = {key: replace(panel, cpus=(4, 6), clients=clients) for key, panel in previous.items()}
    report = compare(source, panels)
    require(not report["without_controls"] and report["overall"]["cases"] == 320
            and len(report["by_problem"]) == 10 and all(s["cases"] == 64 for s in report["schedules"].values()),
            "different target-ready control coverage")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    pairs = parser.add_mutually_exclusive_group()
    pairs.add_argument("--tested", action="store_const", dest="source", const=trial_tested_pairs)
    pairs.add_argument("--gather", action="store_const", dest="source", const=trial_gather_pairs)
    pairs.add_argument("--ready", action="store_true", help="compare the fixed pair on ten target-ready problems")
    parser.set_defaults(source=trial_indexed_baseline)
    args = parser.parse_args()
    if args.ready:
        from . import trial_ready_clients
        result = ready_score(trial_ready_clients)
    else:
        result = score(args.source)
    print(json.dumps(result, indent=2, allow_nan=False))
