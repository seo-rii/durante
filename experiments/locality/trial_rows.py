"""Replay direct measurements with and without a checked copy of the next row."""
from collections import Counter, defaultdict
from fractions import Fraction
from statistics import median

from . import (default_model as model, phase_summary, revision, trial_dispatch, trial_indexed,
               trial_limits as limits, trial_package as package, trial_projection as projection,
               trial_startup as startup, trial_submissions, trial_v15r1, trial_worker as worker)
from collect import require


CLIENTS = dict(base="6539d71f957f70c923c213dda7d0c1fcbb6750ae28373ae4686f84a764dfd2a2",
               plus="0512ab431663278cf046f3e5821fc6a96b5c39acd66b5b4440b31ef240163749")
BATCHES = {**trial_dispatch.BATCHES, "unseen": limits.UNSEEN}
PINS = {
    0: "20ccb22898f5c84674f81636f42649de3653e3636669d07172878827f79c29cc",
    2: "6fe932b4d84ef6b49de83f0f3e31039b0107a40cd39a2b8aee1aef51460b01f1",
}


def studies():
    # Launch the diagnostic and transfer controls first. Preserve the
    # registered order of native and metered runs inside every panel.
    first = ("challenges", "unseen", "density")
    order = (*first, *(key for key in BATCHES if key not in first))
    yield from trial_dispatch.studies(batches={k: BATCHES[k] for k in order}, clients=CLIENTS)


def read(cpu):
    require(type(cpu) is int and cpu in worker.CPUS and cpu in PINS, "unregistered row CPU")
    data = revision.read(model.HERE / f"rows-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[cpu] and data.keys() == dict(studies()).keys(),
            "different row measurements")
    return data


def paired_groups():
    """The native runs in each direct panel measure cost. Worker votes define the deadlines."""
    by_cpu = {cpu: read(cpu) for cpu in worker.CPUS}
    panels = trial_indexed.measured(clients=CLIENTS, reader=by_cpu.__getitem__, panels=studies())
    groups = {k: startup.measurements(batch, {name: panels[name] for name in batch.studies})
              for k, batch in trial_dispatch.BATCHES.items()}
    native, seen = [], set()
    for cpu in worker.CPUS:
        data = trial_v15r1.read("native", cpu)
        trial_v15r1.checked(data, "native", cpu, seen)
        native.append(data)
    groups["unseen"] = package.native_group(native, {k: panels[k] for k in limits.UNSEEN.studies})
    startup.disjoint(groups.values())
    return list(by_cpu.values()), groups


def delay_ranges(runs):
    """Compare all four readings, including variation within each client."""
    cases = defaultdict(lambda: {arm: [] for arm in CLIENTS})
    for run in runs:
        for name, panel in run.items():
            for row in panel["rows"]:
                if row["arm"] != "native":
                    cases[f"{name}/{row['case']}"][row["arm"]].append(row["activity"]["load_delay_x4"])
    higher, lower = [], []
    for case, values in cases.items():
        a, b = values["base"], values["plus"]
        require(len(a) == len(b) == 4, "incomplete row repetitions")
        gap = max(min(b) - max(a), min(a) - max(b))
        if gap > 0:
            (higher if min(b) > max(a) else lower).append(dict(case=case, gap=gap, **values))

    def summary(rows):
        return dict(count=len(rows), largest=sorted(rows, key=lambda r: (-r["gap"], r["case"]))[:5])

    return dict(cases=len(cases), higher=summary(higher), lower=summary(lower),
                overlap=len(cases) - len(higher) - len(lower))


def relative_cost(runs):
    """Give each input and build equal weight, keeping the two CPU orders separate."""
    result = {}
    for cpu, run in zip(worker.CPUS, runs, strict=True):
        ratios = []
        for panel in run.values():
            times = defaultdict(Counter)
            for row in panel["rows"]:
                if row["arm"] in CLIENTS:
                    times[row["case"]][row["arm"]] += row["cpu_ns"]
            # The panel checker verifies exactly two passes per client.
            for pair in times.values():
                require(pair["base"] > 0 and pair["plus"] > 0, "missing paired CPU time")
                ratios.append(Fraction(pair["plus"], pair["base"]))
        ratios.sort()
        n = len(ratios)
        require(n > 0, "missing CPU measurements")
        result[cpu] = dict(n=n, median=float(median(ratios)), p05=float(ratios[(5 * n - 1) // 100]),
                           p95=float(ratios[(95 * n - 1) // 100]), faster=sum(v < 1 for v in ratios),
                           equal=ratios.count(1))
    return result


def repeat_decisions(before, after, clocks):
    """At each settled limit count correct readings out of four for each client."""
    table = [[0] * 5 for _ in range(5)]
    for key, (_, clock) in clocks.items():
        group = before[key]
        for (i, ms), cell in group["cells"].items():
            target = trial_submissions.reference([cell])
            if target is None:
                continue
            spec = group["specs"][i]
            limit = ms * projection.MS
            correct = []
            for source in (group, after[key]):
                hits = 0
                for cpu in worker.CPUS:
                    samples = source["samples"][spec["problem"], spec["label"], cpu]
                    require(len(samples) == 2, "missing row repeat")
                    for sample in samples:
                        timeout = clock.project(*sample, ticks=model.TICKS) > limit
                        hits += timeout == (target == limits.votes.TLE)
                correct.append(hits)
            a, b = correct
            table[a][b] += 1
    return dict(correct_counts=table, corrected=table[0][4], regressed=table[4][0],
                base_split=sum(map(sum, table[1:4])), plus_split=sum(sum(row[1:4]) for row in table))


def compare(groups, clocks):
    before, after = ({k: groups[arm][k] for k in clocks} for arm in CLIENTS)
    result = trial_v15r1.compare(before, after, clocks, clients=CLIENTS, arms=CLIENTS)
    repeats = repeat_decisions(before, after, clocks)
    require(sum(map(sum, repeats["correct_counts"])) == result["base"]["decisions"]["projected_cpu0"]["n"],
            "different repeated decision count")
    result["repeat_decisions"] = repeats
    return result


def score():
    frozen = model.read_model()
    runs, groups = paired_groups()
    panels = {name: panel for group in groups.values() for name, panel in group["panels"].items()}
    versions = {arm: {k: dict(g, samples=projection.samples(g, runs, arm, frozen))
                      for k, g in groups.items()} for arm in CLIENTS}
    # Never fit on these direct observations or on the two later batches.
    full, omitted = projection.calibrate(projection.history(frozen), frozen)
    require(full == package.FROZEN_CLOCKS and omitted.keys() == phase_summary.HISTORY.keys(),
            "different row calibration")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=CLIENTS,
                launches=sum(p["launches"] for p in panels.values()), cost=phase_summary.acquisition_cost(panels),
                cost_by_cpu=relative_cost(runs), delays=delay_ranges(runs), unseen_server=trial_v15r1.SERVER,
                history=dict(cross_validation=compare(versions, omitted),
                             frozen=compare(versions, dict.fromkeys(omitted, full))),
                density=compare(versions, {"density": full}),
                unseen=compare(versions, {"unseen": full}))


if __name__ == "__main__":
    trial_dispatch.command_line(__doc__, CLIENTS, studies, score)
