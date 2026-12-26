"""Measure native, engine, installed client and live clock CPU time on the same programs."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from . import (benchmark, default_model as model, revision, trial_counters, trial_meter, trial_run,
               trial_saved_update as saved)
from collect import require, uint


CPUS = (1, 3)
ARMS = ("native", "engine", "plain", "live")
PANEL = saved.PANELS["reuse"]
PINS = {
    1: "5432e247ec9e65a3123476d1fd878675aa213d6018f7e5a14eca146e9a6893f4",
    3: "9874dfb77c39ef8ebcc2a93d0abf6780766622d572e45c707db0b82305e5d218",
}


def schedule(specs, cpu):
    """Balance position and ordered neighbors within each group of four launches."""
    require(type(cpu) is int and cpu in CPUS, "unknown launch CPU")
    orders = [tuple(ARMS[(i + offset) % 4] for i in (0, 1, 3, 2)) for offset in range(4)]
    blocks = []
    for i, spec in enumerate(specs):
        order = tuple(arm for j in range(4) for arm in orders[(i + j) % 4])
        blocks.append((spec, order))
    if cpu == CPUS[0]:
        yield from blocks
    else:
        for spec, order in reversed(blocks):
            yield spec, order[::-1]


def summarize(rows):
    """Compare matched case means. Differences of medians can pair unrelated programs."""
    user, system = Counter(), Counter()
    costs, counts = defaultdict(Counter), defaultdict(Counter)
    for row in rows:
        arm, name = row["arm"], row["case"]
        require(arm in ARMS and type(name) is str and name, "unregistered launch")
        u, s = uint(row["user_us"], "user") * 1000, uint(row["system_us"], "system") * 1000
        require(uint(row["cpu_ns"], "CPU") == u + s > 0, "inconsistent launch CPU time")
        user[arm] += u
        system[arm] += s
        costs[name][arm] += u + s
        counts[name][arm] += 1
    require(counts, "empty launch data")
    width = next(iter(counts.values()))[ARMS[0]]
    require(width in (4, 8) and all(c[a] == width for c in counts.values() for a in ARMS),
            "unbalanced launch data")
    n = width * len(counts)
    arms = {}
    for arm in ARMS:
        total = user[arm] + system[arm]
        arms[arm] = dict(cpu_ns=total, user_ns=user[arm], system_ns=system[arm], mean_ns=total / n,
                         median_case_ns=median(row[arm] / width for row in costs.values()))
    steps = {}
    for before, after in zip(ARMS, ARMS[1:]):
        changes = [(row[after] - row[before]) / width for row in costs.values()]
        steps[f"{after}-{before}"] = dict(
            delta_ns_per_run=(arms[after]["cpu_ns"] - arms[before]["cpu_ns"]) / n,
            delta_user_ns_per_run=(user[after] - user[before]) / n,
            delta_system_ns_per_run=(system[after] - system[before]) / n,
            median_case_delta_ns=median(changes), faster_cases=sum(delta < 0 for delta in changes))
    return dict(cases=len(counts), runs_per_arm=n, arms=arms, steps=steps)


def protocol(cpu):
    require(type(cpu) is int and cpu in CPUS, "unknown launch CPU")
    return dict(cpu=cpu, registration=PANEL.registration, aslr_disabled=False, arms=list(ARMS),
                engine_options=benchmark.ENGINE, options=benchmark.CLIENT, child_env=benchmark.overhead.CHILD_ENV,
                drrun=model.read_model()["engine"]["drrun"], core=model.R1_CORE, client=model.R1_CLIENT,
                **trial_meter.timer_fields(60))


def checked(data, cpu):
    meta = data["meta"]
    require(set(data) == {"meta", "rows"} and all(type(meta.get(k)) is str and meta[k] for k in ("kernel", "machine"))
            and model.exact_object(meta, dict(protocol(cpu), kernel=meta["kernel"], machine=meta["machine"])),
            "different launch protocol")
    specs = saved.cases("reuse")
    require(model.fingerprint(specs) == PANEL.registration and len(specs) == 64
            and len(data["rows"]) == len(specs) * 16, "incomplete launches")
    fields = {"case", "arm", "stdout_sha256", "cpu_ns", "wall_ns", "user_us", "system_us", "peak_kib"}
    expected = ((spec, arm) for spec, order in schedule(specs, cpu) for arm in order)
    for row, (spec, arm) in zip(data["rows"], expected, strict=True):
        metered = arm in ("plain", "live")
        require(set(row) == (fields.union(trial_counters.FIELDS) if metered else fields)
                and row["arm"] == arm and row["case"] == spec["name"] and row["stdout_sha256"] == spec["stdout"]
                and uint(row["wall_ns"], "wall") > 0, "different launch order, output or timer")
        uint(row["peak_kib"], "peak")
        if metered:
            require(row["activity"]["version"] == 2, "different launch activity")
            model.features(dict(row, arm="v15"))
    return summarize(data["rows"])


def capture(install, cpu, path, prepared=None):
    require(not path.exists() and os.sched_getaffinity(0) == {cpu} and cpu in CPUS
            and not int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "use a new file, pin CPU, enable ASLR")
    drrun = install / "dynamorio/bin64/drrun"
    client = install / "lib/libdurante.so"
    host = benchmark.overhead.host_identity(cpu)
    meta = dict(protocol(cpu), machine=host["cpu"]["model name"], kernel=host["kernel"])
    require(trial_run.digest(client) == meta["client"] and trial_run.digest(drrun) == meta["drrun"]
            and trial_run.digest(install / "dynamorio/lib64/release/libdynamorio.so") == meta["core"]
            and trial_run.digest(install / "dynamorio/.durante-runtime.json") == trial_run.BACKPORT_MANIFEST,
            "different launch installation")
    rows = []
    with TemporaryDirectory() as tmp, trial_meter.timer_owner():
        root = Path(tmp)
        timer = trial_meter.build_timer(root, seconds=60)
        specs = saved.cases("reuse")
        if prepared is None:
            prepared = root
            require(PANEL.prepare(root) == specs, "different launch programs")
        for spec, order in schedule(specs, cpu):
            case = benchmark.Case(prepared / spec["binary"], (prepared / spec["stdin"]).read_bytes(), spec["stdout"])
            require(trial_run.digest(case.binary) == spec["binary"] and benchmark.sha(case.stdin) == spec["stdin"],
                    "different launch program or input")
            for arm in order:
                mode = "v15" if arm in ("plain", "live") else arm
                row = benchmark.measure(spec["name"], case, mode, drrun, {"v15": client}, arm == "live",
                                        timer=timer, timeout=60)
                rows.append(dict(row, arm=arm, stdout_sha256=case.stdout_sha256))
    data = dict(meta=meta, rows=rows)
    checked(data, cpu)
    revision.write(path, data)
    print(model.fingerprint(data))


def score():
    rows, by_cpu, hosts = [], {}, set()
    for cpu in CPUS:
        require(cpu in PINS, "missing launch recording")
        data = trial_counters.pinned(f"launch-cost-cpu{cpu}.json.gz", PINS[cpu])
        by_cpu[cpu] = checked(data, cpu)
        hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
        rows.extend(data["rows"])
    require(len(hosts) == 1, "different launch hosts")
    by_problem, by_size = defaultdict(list), defaultdict(list)
    for row in rows:
        problem, _, size, _ = row["case"].split("/")
        by_problem[problem].append(row)
        by_size[f"{problem}/{size}"].append(row)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, client=model.R1_CLIENT,
                overall=summarize(rows), by_cpu=by_cpu,
                by_size={name: summarize(group) for name, group in sorted(by_size.items())},
                by_problem={name: summarize(group) for name, group in sorted(by_problem.items())})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, metavar="INSTALL")
    parser.add_argument("--cpu", type=int, choices=CPUS)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--prepared", type=Path, help="reuse binaries and stdin verified against the original hashes")
    args = parser.parse_args()
    if args.capture and args.cpu and args.archive:
        capture(args.capture.resolve(), args.cpu, args.archive, args.prepared.resolve() if args.prepared else None)
    elif any(vars(args).values()):
        parser.error("use --capture, --cpu and --archive together")
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))
