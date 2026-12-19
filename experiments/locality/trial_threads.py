"""Observe the same programs alone, on separate cores, and on reported SMT siblings."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from fractions import Fraction
from itertools import permutations
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic_ns

from . import (benchmark, default_model as model, device_metrics as metrics, revision,
               trial_replay as replay, walk_measure as trial)
from collect import require, uint

PANELS = replay.SUSTAINED | replay.COMPLEXITY
CPUS = trial.CPUS
SIBLINGS = {0: 4, 2: 6}
MODES = ("single", "separate", "sibling")
ORDERS = tuple(permutations(MODES))
TOPOLOGY = {str(cpu): [c, s] for c, s in SIBLINGS.items() for cpu in (c, s)}
PINS = {
    0: "a33d0d9d9fa0a174761900f19ca8940f2b5fcd327f4fc59f6933ea68e67bd213",
    2: "748ddfdce850a1dbcc119327da0d271f23759efc52a0103d933287933cb76de4",
}


def lanes(cpu, mode):
    require(cpu in CPUS and mode in MODES, "unexpected placement")
    if mode == "single":
        return (cpu,)
    return cpu, SIBLINGS[cpu] if mode == "sibling" else CPUS[1 - CPUS.index(cpu)]


def schedule(study, cpu):
    """Keep guest order. Rotate placement order on successive visits to an input."""
    return [(key, arm) for key, arm in study.schedule(cpu) if arm in ("plus", "native")]


def placements(study, cpu):
    index = {key: i for i, key in enumerate(sorted(study.labels(), key=model.fingerprint))}
    visits = Counter()
    for key, arm in schedule(study, cpu):
        # Use every permutation for the first six native rounds.
        slot = (visits[key] + index[key]) % len(ORDERS)
        order = ORDERS[slot] if cpu == CPUS[0] else ORDERS[slot][::-1]
        visits[key] += 1
        for mode in order:
            yield key, arm, mode


def topology(cpu):
    path = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list")
    return sorted(map(int, path.read_text().strip().split(",")))


def launch(cpu, barrier, label, case, arm, driver, client, timer):
    # Linux sets affinity per calling thread. The timer and child inherit it.
    os.sched_setaffinity(0, {cpu})
    require(os.sched_getaffinity(0) == {cpu}, "different thread affinity")
    window = {}

    @contextmanager
    def together():
        # Finish both input files before releasing the timers. Reading the
        # records after wait4 should not make the overlap look smaller.
        barrier.wait(timeout=10)
        window["start"] = monotonic_ns()
        yield
        window["end"] = monotonic_ns()

    row = benchmark.measure(label, case, "v15" if arm == "plus" else "native",
                            driver, {"v15": client}, arm == "plus", timer=timer, sample_window=together())
    return dict(cpu=cpu, **window, reading=dict(row, arm=arm, stdout_sha256=case.stdout_sha256))


def capture(cpu, driver, client, checkpoints=None):
    require(cpu in CPUS and set(CPUS) | set(SIBLINGS.values()) <= os.sched_getaffinity(0),
            "allow both cores and both hardware threads")
    require(not int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "enable ASLR")
    metadata = {str(c): topology(c) for c in (*CPUS, *SIBLINGS.values())}
    prices = model.read_model()
    core = driver.parent.parent / "lib64/release/libdynamorio.so"
    require(benchmark.sha(driver.read_bytes()) == prices["engine"]["drrun"]
            and benchmark.sha(core.read_bytes()) == prices["engine"]["core"]
            and benchmark.sha(client.read_bytes()) == trial.FEEDBACK, "different runtime")
    host = benchmark.overhead.host_identity(cpu)
    meta = dict(cpu=cpu, kernel=host["kernel"], machine=host["cpu"]["model name"],
                model=model.FROZEN_SHA256, clients=dict(plus=trial.FEEDBACK),
                aslr_disabled=False, options=benchmark.CLIENT, clock=True, timer=trial.TIMER_BINARY,
                timer_source=trial.TIMER_SOURCE, child_env=benchmark.overhead.CHILD_ENV)
    panels = {}
    require(metadata == TOPOLOGY, "unexpected SMT topology")
    if checkpoints is not None:
        checkpoints.mkdir(exist_ok=True)
        paths = [checkpoints / (name + ".json.gz") for name in PANELS]
        require(set(checkpoints.iterdir()) == set(paths[:sum(p.exists() for p in paths)]),
                "expected a consecutive set of complete panels")
    with trial.timer_owner(), TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
        timer = trial.build_timer(Path(tmp))
        for name, study in PANELS.items():
            path = None if checkpoints is None else checkpoints / (name + ".json.gz")
            if path is not None and path.exists():
                previous = revision.read(path)
                require(model.exact_object(previous["meta"], meta)
                        and model.fingerprint(previous["topology"]) == model.fingerprint(metadata), "different checkpoint host")
                panel_runs(previous["panel"], cpu, study, meta)
                panels[name] = previous["panel"]
                continue
            groups = []
            with TemporaryDirectory() as work:
                plan, cases = study.prepare(Path(work))
                require(model.fingerprint(plan) == study.registration, "different native inputs")
                for label, arm, mode in placements(study, cpu):
                    cpus = lanes(cpu, mode)
                    barrier = Barrier(len(cpus))
                    futures = [pool.submit(launch, lane, barrier, label, cases[label], arm, driver, client, timer)
                               for lane in cpus]
                    groups.append(dict(mode=mode, runs=[f.result() for f in futures]))
            panels[name] = dict(registration=study.registration, groups=groups)
            if path is not None:
                panel_runs(panels[name], cpu, study, meta)
                revision.write(path, dict(meta=meta, topology=metadata, panel=panels[name]))
    return dict(meta=meta, topology=metadata, panels=panels)


def overlap(runs):
    """Conservative bound on the shared fraction of the shorter timer interval."""
    durations = []
    for r in runs:
        elapsed = uint(r["reading"]["wall_ns"], "child wall time")
        require(0 < elapsed <= uint(r["end"], "end") - uint(r["start"], "start"),
                "timer outside observation")
        durations.append(elapsed)
    require(len(runs) in (1, 2), "invalid number of runners")
    span = max(r["end"] for r in runs) - min(r["start"] for r in runs)
    return Fraction(max(0, sum(durations) - span), min(durations))


def cpu_overlap(runs):
    """Estimate simultaneous use from the two single-threaded native wait4 totals."""
    a, b = runs
    times = [uint(r["reading"]["cpu_ns"], "CPU time") for r in (a, b)]
    require(min(times) > 0, "missing CPU time")
    span = max(a["end"], b["end"]) - min(a["start"], b["start"])
    # Discount a microsecond for each of the four user/system entries.
    # Scheduling and timer accounting need not resolve to the same instant.
    return min(Fraction(1), Fraction(max(0, sum(times) - span - 4_000), min(times)))


def panel_runs(data, cpu, study, meta):
    """Verify both launches, even though only the primary supplies the comparison."""
    require(data.keys() == {"registration", "groups"} and data["registration"] == study.registration,
            "different programs")
    plan = study.plan()
    prices = model.read_model()
    lanes_seen = {(m, c): [] for m in MODES for c in lanes(cpu, m)}
    sharing = {m: {"native": [], "plus": [], "native_cpu": []} for m in MODES[1:]}
    end = 0
    for (case, arm, mode), group in zip(placements(study, cpu), data["groups"], strict=True):
        runs = group["runs"]
        require(group.keys() == {"mode", "runs"} and group["mode"] == mode
                and tuple(uint(r["cpu"], "lane") for r in runs) == lanes(cpu, mode), "different placement")
        fraction = overlap(runs)
        require(min(r["start"] for r in runs) >= end, "overlapping trials")
        end = max(r["end"] for r in runs)
        if mode != "single":
            sharing[mode][arm].append(fraction)
            if arm == "native":
                sharing[mode]["native_cpu"].append(cpu_overlap(runs))
        for r in runs:
            require(r.keys() == {"cpu", "start", "end", "reading"} and
                    r["reading"]["arm"] == arm and r["reading"]["case"] == case, "different guest")
            lanes_seen[mode, r["cpu"]].append(r["reading"])
    primary = {}
    expected = schedule(study, cpu)
    # The companion repeats the primary CPU's order, including when pinned
    # to a CPU normally used with the reverse order.
    current = replace(study, clients=dict(plus=trial.FEEDBACK), schedule=lambda _: expected)
    for (mode, lane), readings in lanes_seen.items():
        run = dict(meta=dict(meta, cpu=lane, registration=study.registration), rows=readings)
        rows = current.checked(run, lane, plan, prices)
        require(rows.keys() == set(study.labels()) and
                all(len(row["native"]) == 8 and len(row["plus"]) == 2 for row in rows.values()),
                "incomplete thread comparison")
        if lane == cpu:
            primary[mode] = rows
    return primary, sharing


def checked(data, cpu):
    require(data.keys() == {"meta", "topology", "panels"} and model.fingerprint(data["topology"]) == model.fingerprint(TOPOLOGY)
            and data["panels"].keys() == PANELS.keys(), "different CPU pairing")
    meta = data["meta"]
    require(uint(meta["cpu"], "CPU") == cpu and "registration" not in meta, "wrong capture CPU")
    results = {}
    end = 0
    for name, study in PANELS.items():
        panel = data["panels"][name]
        results[name] = panel_runs(panel, cpu, study, meta)
        require(min(r["start"] for r in panel["groups"][0]["runs"]) >= end, "overlapping panels")
        end = max(r["end"] for r in panel["groups"][-1]["runs"])
    return results


def read(cpu):
    data = revision.read(model.HERE / f"threads-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[cpu], "different concurrency archive")
    return data


def timing_summary(panels, alone):
    estimates = replay.summary(panels, "plus")
    ratios, cost, native, reference_total = [], [], [], 0
    alternate = {}
    for name, panel in panels.items():
        rows = panel["arms"]["plus"]
        previous = alone[name]["arms"]["plus"]["timings"]
        # Treat the first native time on the same CPU without a second
        # guest as another prediction of time in this placement.
        readings = {}
        for key, pair in rows["timings"].items():
            readings[key] = []
            for row, reference in zip(pair, previous[key], strict=True):
                later = model.native.twice_median(row["references"][1:])
                single = model.native.twice_median(reference["references"][1:])
                ratios.append(Fraction(later, single))
                native.append(later)
                reference_total += single
                cost.append(row["first"]["cpu_ns"])
                readings[key].append(dict(row, estimates=reference["references"][:2]))
        alternate[name] = dict(arms=dict(plus=dict(rows, timings=readings)))
    solo = replay.summary(alternate, "plus")
    return dict(estimate=estimates, native_over_single_median=float(median(ratios)),
                native_over_single_total=sum(native) / reference_total,
                first_cost_over_native=2 * sum(cost) / sum(native),
                single_cpu=dict(absolute=solo["held_absolute"]["durante"],
                                **{k: dict(order=solo[k]["agreed_125"]["durante"]["both"],
                                          ratio=solo[k]["durante"]["worse_of_two"])
                                   for k in ("methods", "changes", "builds")}))


def score(data):
    captures = [checked(d, c) for d, c in zip(data, CPUS, strict=True)]
    require(all(data[0]["meta"][k] == data[1]["meta"][k] for k in ("kernel", "machine")),
            "different CPU host")
    panels = {mode: {} for mode in MODES}
    spans = dict(native=[], predicted=[], cost=[])
    for name, study in PANELS.items():
        current = replace(study, clients=dict(plus=trial.FEEDBACK))
        for mode in MODES:
            groups = [r[name][0][mode] for r in captures]
            primary = sum(len(rows["native"]) + len(rows["plus"]) for group in groups for rows in group.values())
            panel = current.score_groups(groups, primary)
            results = panel["arms"]["plus"]
            results["builds"] = trial.contrasts(results["timings"], replay.build_pairs(study), choices=True)
            panels[mode][name] = panel
        for key in study.labels():
            values = [r[name][0][mode][key] for r in captures for mode in MODES]
            for k, readings in (("native", [model.native.twice_median(x["native"][1:]) for x in values]),
                                ("predicted", [t["ns"] for x in values for t in x["plus"]]),
                                ("cost", [t["cpu_ns"] for x in values for t in x["plus"]])):
                spans[k].append(Fraction(max(readings), min(readings)))
    placements_by_mode = {}
    for mode in MODES:
        result = timing_summary(panels[mode], panels["single"])
        if mode != "single":
            for arm in ("native", "plus", "native_cpu"):
                fractions = [t for r in captures for _, s in r.values() for t in s[mode][arm]]
                result[arm + "_overlap"] = dict(n=len(fractions), median=float(median(fractions)),
                                                zero=fractions.count(0), minimum=float(min(fractions)),
                                                half=sum(f * 2 >= 1 for f in fractions))
        placements_by_mode[mode] = result
    return dict(authority="diagnostic_only", client=trial.FEEDBACK, placements=placements_by_mode,
                spans={k: dict(metrics.spread(v), equal=v.count(1),
                               within_one_percent=sum(100 * f <= 101 for f in v)) for k, v in spans.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--checkpoints", type=Path, help="retain and reuse whole panels from this capture")
    parser.add_argument("--drrun", type=Path)
    parser.add_argument("--client", type=Path)
    parser.add_argument("--cpu", type=int, choices=CPUS)
    args = parser.parse_args()
    params = (args.cpu, args.drrun, args.client)
    if args.capture is None:
        if args.checkpoints is not None or any(x is not None for x in params):
            parser.error("supply --capture with runtime options")
        print(json.dumps(score([read(c) for c in CPUS]), allow_nan=False, indent=2))
        return
    if None in params or args.capture.exists():
        parser.error("supply --cpu, --drrun, --client and a fresh capture path")
    data = capture(args.cpu, args.drrun.resolve(), args.client.resolve(), args.checkpoints)
    checked(data, args.cpu)
    revision.write(args.capture, data)
    print(model.fingerprint(data))


if __name__ == "__main__":
    main()
