"""Compare the ordinary live counter before and after the register multiply change."""
import argparse
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from . import (benchmark, default_model as model, device_votes as votes, phase_summary, revision,
               trial_counters, trial_dispatch, trial_limits, trial_meter, trial_prospective, trial_rows,
               trial_run, trial_startup, trial_submissions, trial_v15r1, trial_worker, worker_clock)
from collect import require, uint

CPUS = (0, 3)
CLIENTS = dict(base=trial_rows.CLIENTS["plus"],
               plus="8c8eccb3c7aba38243c926653774c0b029bba8f0a6a93db6db2b349396379cf1")
# A subset of these nine problems was used to choose the candidate.
SCREEN = {"affine", "ledger", "edits", "thresholds", "pursuit", "prefixes", "districts", "hullarea", "runlength"}
REGISTRATION = "c13eef71260256550ea7aa434ee8ee68c852076fa3630f5e97cf48ffb14e1ecb"
PINS = {
    0: "03268c96d8a092463b626bde12da8f95e29d3176870c47c6964b01a09a55c788",
    3: "1bd14942702a312736d6bcbf98f882ff6564e4a77a0cf689a7204b2c5b2bd6f5",
}


def cases(root=None):
    """Bind the schedule to the registered binaries, inputs and answers, optionally rebuilding them."""
    specs = []
    batches = {**trial_dispatch.BATCHES, **trial_prospective.BATCHES}
    for problem, study in trial_dispatch.studies(batches=batches):
        plan = study.plan()
        if root is not None:
            with TemporaryDirectory(dir=root) as tmp:
                actual, prepared = study.prepare(Path(tmp))
                require(model.fingerprint(actual) == study.registration and set(prepared) == set(study.labels()),
                        "different entry build or inputs")
                for label, case in prepared.items():
                    build, sample = label.split("/", 1)
                    binary = root / plan["builds"][build]["binary"]
                    if not binary.exists():
                        binary.write_bytes(case.binary.read_bytes())
                        binary.chmod(0o700)
                    stdin = root / plan["samples"][sample]["stdin"]
                    if not stdin.exists():
                        stdin.write_bytes(case.stdin)
        for label in study.labels():
            build, sample = label.split("/", 1)
            spec = plan["samples"][sample]
            specs.append(dict(name=problem + "/" + label, binary=plan["builds"][build]["binary"],
                              stdin=spec["stdin"], stdout=spec["stdout"]))
    specs.sort(key=lambda r: r["name"])
    require(model.fingerprint(specs) == REGISTRATION, "different entry registrations")
    return specs


@dataclass(frozen=True)
class Panel:
    clients: dict
    registration: str = REGISTRATION
    prepare: Callable = cases
    cpus: tuple = CPUS
    native_each_side: int = 0


ENTRY = Panel(CLIENTS)


def schedule(specs, cpu, panel=ENTRY):
    """Opposite orders on the two CPUs, with both orders for every case."""
    require(type(cpu) is int and cpu in panel.cpus, "unexpected entry CPU")
    sequence = sorted(specs, key=lambda r: benchmark.sha(r["name"].encode()))
    items = list(enumerate(sequence))
    native = ("native",) * panel.native_each_side
    reverse = cpu == panel.cpus[1]
    for i, spec in reversed(items) if reverse else items:
        a, b = ("base", "plus") if (i + reverse) % 2 == 0 else ("plus", "base")
        yield spec, (*native, a, b, b, a, *native)


def protocol(cpu, frozen, panel=ENTRY):
    return dict(cpu=cpu, aslr_disabled=False, clock=True, options=benchmark.CLIENT,
                engine_options=benchmark.ENGINE, child_env=benchmark.overhead.CHILD_ENV,
                drrun=frozen["engine"]["drrun"], core=model.R1_CORE, registration=panel.registration,
                clients=panel.clients, model=model.FROZEN_SHA256, **trial_meter.timer_fields(60))


def capture(cpu, drrun, clients, out, panel=ENTRY):
    require(type(cpu) is int and cpu in panel.cpus and not out.exists() and os.sched_getaffinity(0) == {cpu}
            and not int(Path("/proc/self/personality").read_text(), 16) & 0x40000,
            "use a new output, pin the CPU and enable ASLR")
    frozen = model.read_model()
    require({k: trial_run.digest(v) for k, v in clients.items()} == panel.clients
            and len({len(str(p)) for p in clients.values()}) == 1, "different clients or path lengths")
    root = drrun.parent.parent
    require(trial_run.digest(drrun) == frozen["engine"]["drrun"]
            and trial_run.digest(root / "lib64/release/libdynamorio.so") == model.R1_CORE
            and trial_run.digest(root / ".durante-runtime.json") == trial_run.BACKPORT_MANIFEST,
            "different entry runtime")
    host = benchmark.overhead.host_identity(cpu)
    meta = dict(protocol(cpu, frozen, panel), machine=host["cpu"]["model name"], kernel=host["kernel"])
    rows = []
    with TemporaryDirectory() as tmp, trial_meter.timer_owner():
        work = Path(tmp)
        timer = trial_meter.build_timer(work, seconds=60)
        specs = panel.prepare(work)
        require(model.fingerprint(specs) == panel.registration, "different paired inputs")
        for spec, order in schedule(specs, cpu, panel):
            case = benchmark.Case(work / spec["binary"], (work / spec["stdin"]).read_bytes(), spec["stdout"],
                                  spec.get("instructions"))
            require(trial_run.digest(case.binary) == spec["binary"] and benchmark.sha(case.stdin) == spec["stdin"],
                    "different program or input")
            for arm in order:
                metered = arm != "native"
                row = benchmark.measure(spec["name"], case, "v15" if metered else "native", drrun,
                                        {"v15": clients.get(arm)}, metered, timer=timer, timeout=60)
                rows.append(dict(row, arm=arm, stdout_sha256=case.stdout_sha256))
    data = dict(meta=meta, rows=rows)
    checked(data, cpu, specs, frozen, panel)
    revision.write(out, data)
    print(model.fingerprint(data))


def checked(data, cpu, specs, frozen, panel=ENTRY):
    """Validate identities, order and timers, then return both readings per client."""
    return checked_run(data, cpu, specs, frozen, panel)[0]


def checked_run(data, cpu, specs, frozen, panel):
    """Return the same priced measurements by case and in capture order."""
    meta = data["meta"]
    require(set(data) == {"meta", "rows"}
            and all(isinstance(meta.get(k), str) and meta[k] for k in ("kernel", "machine"))
            and model.fingerprint(meta) == model.fingerprint(
                dict(protocol(cpu, frozen, panel), kernel=meta["kernel"], machine=meta["machine"])),
            "different entry protocol")
    rows = data["rows"]
    width = 4 + 2 * panel.native_each_side
    require(len(rows) == width * len(specs) and model.fingerprint(specs) == panel.registration,
            "incomplete entry schedule")
    fields = {"case", "arm", "stdout_sha256", "cpu_ns", "wall_ns", "user_us", "system_us", "peak_kib"}
    metered = fields.union(trial_counters.FIELDS)
    result = {}
    ordered = []
    for i, (spec, order) in enumerate(schedule(specs, cpu, panel)):
        group = {"base": [], "plus": []}
        for arm, row in zip(order, rows[width * i:width * (i + 1)], strict=True):
            require(set(row) == (fields if arm == "native" else metered)
                    and row["case"] == spec["name"] and row["arm"] == arm
                    and row["stdout_sha256"] == spec["stdout"] and uint(row["wall_ns"], "wall") > 0
                    and uint(row["cpu_ns"], "CPU") > 0 and
                    row["cpu_ns"] == 1000 * (uint(row["user_us"], "user") + uint(row["system_us"], "system")),
                    "different entry measurement")
            uint(row["peak_kib"], "peak")
            if arm == "native":
                group.setdefault("native", []).append(row["cpu_ns"])
                continue
            require(row["activity"]["version"] == 2, "different activity version")
            if "instructions" in spec:
                require(row["instructions"] == spec["instructions"] and row["movs_bytes"] == row["stos_bytes"] == 0,
                        "different instruction or REP counts")
            work = model.features(dict(row, arm="v15"))
            ns = model.estimate_ns(work, frozen)
            sample = dict(row, estimate_ns=ns, worker_ns=worker_clock.WORKER(ns, work, frozen))
            group[arm].append(sample)
            ordered.append(sample)
        require(spec["name"] not in result, "duplicate paired case")
        result[spec["name"]] = group
    return result, ordered


def read(cpu):
    require(type(cpu) is int and cpu in CPUS, "unregistered entry CPU")
    return trial_counters.pinned(f"entry-cpu{cpu}.json.gz", PINS[cpu])


def cost(groups):
    """Charge both repetitions. Give every input and build equal weight in the quantiles."""
    total = {arm: Counter() for arm in CLIENTS}
    ratios = []
    for arms in groups.values():
        pair = Counter()
        for arm, samples in arms.items():
            for row in samples:
                total[arm].update({k: row[k] for k in ("cpu_ns", "user_us", "system_us")})
                pair[arm] += row["cpu_ns"]
        ratios.append(Fraction(pair["plus"], pair["base"]))
    ratios.sort()
    n = len(ratios)
    return dict(cases=n, total=total, ratio=total["plus"]["cpu_ns"] / total["base"]["cpu_ns"],
                p05=float(ratios[(5 * n - 1) // 100]), median=float(median(ratios)),
                p95=float(ratios[(95 * n - 1) // 100]), faster=sum(x < 1 for x in ratios),
                equal=ratios.count(1))


def differences(pairs):
    """Count changed counters and decisions at the twelve powers of two from 1 to 2,048 ms."""
    changed = Counter()
    exact = same = deadlines = n = 0
    worst = Fraction(1)
    for a, b in pairs:
        n += 1
        fields = [k for k in trial_counters.FIELDS if a[k] != b[k]]
        changed.update(fields)
        exact += not fields
        x, y = sorted((a["worker_ns"], b["worker_ns"]))
        same += x == y
        worst = max(worst, Fraction(y, x))
        # A time exactly on the limit is still eligible.
        deadlines += sum(x <= (1_000_000 << bit) < y for bit in range(12))
    return dict(pairs=n, exact=exact, changed=changed, same_estimate=same, worst_ratio=float(worst),
                different_decisions=deadlines)


def summarize(groups, *, screen_problems=SCREEN):
    by_problem = defaultdict(dict)
    other, screen = {}, {}
    between, within = [], []
    for name, arms in groups.items():
        problem = name.split("/", 1)[0]
        by_problem[problem][name] = arms
        (screen if problem in screen_problems else other)[name] = arms
        # ABBA and BAAB give one adjacent pair in each order.
        between.extend(zip(arms["base"], arms["plus"], strict=True))
        within.extend(arms.values())
    return dict(all=cost(groups), screen=cost(screen), remaining=cost(other),
                problems={k: cost(v) for k, v in sorted(by_problem.items())},
                between=differences(between), within=differences(within))


def server_group(batch, captures, *, include_censored=False):
    """Consume native schedules already validated together by trial_v15r1.captures."""
    specs = trial_limits.registered(batch)
    return dict(specs=specs, panels=batch.studies, deadlines=batch.deadlines,
                cells=trial_limits.collect_votes(captures),
                finishes=trial_worker.finish_times(captures, specs, max(batch.deadlines),
                                                   include_censored=include_censored))


def historical_groups():
    """Older votes use the original server and each batch's own grid."""
    for key, batch in phase_summary.HISTORY.items():
        specs = trial_limits.registered(batch)
        captures = [trial_limits.read(cpu, batch) for cpu in trial_worker.CPUS]
        cells = trial_limits.vote_cells(captures, specs, deadlines=batch.deadlines)
        yield key, dict(specs=specs, panels=batch.studies, deadlines=batch.deadlines, cells=cells,
                        finishes=trial_worker.finish_times(captures, specs, max(batch.deadlines)))


def native_groups():
    """Read only the worker receipts that supply native votes and times."""
    keys = trial_v15r1.PROSPECTIVE[0], trial_v15r1.LATER[0]
    runs = {k: [] for k in keys}
    for key, _, data, _ in trial_v15r1.captures(keys):
        runs[key].append(data)
    for key, captures in runs.items():
        yield server_group(trial_v15r1.TRANSFERS[key], captures)
    for _, group in historical_groups():
        yield group


def references(specs, *, groups=None):
    """Use the same four later native votes for every client, CPU and repetition."""
    index = {s["name"]: s for s in specs}
    require(len(index) == len(specs), "duplicate diagnostic input")
    groups = list(native_groups() if groups is None else groups)
    trial_startup.disjoint(groups)
    limits, times = {}, {}
    for group in groups:
        for (problem, label), pair in group["finishes"].items():
            name = problem + "/" + label
            require(name not in times and len(pair) == 2 and all(len(run) == 3 for run in pair),
                    "different native timings")
            times[name] = sum(t for run in pair for t in run[1:])
        for (i, ms), cell in group["cells"].items():
            request = group["specs"][i]
            name = request["problem"] + "/" + request["label"]
            require(name in index, "missing diagnostic input")
            spec = index[name]
            require((spec["binary"], spec["stdin"], spec["stdout"]) ==
                    (request["binary_sha256"], request["input_sha256"], request["expected_sha256"])
                    and (name, ms) not in limits, "different or duplicate worker case")
            limits[name, ms] = trial_submissions.reference([cell])
    require(times and {name for name, _ in limits} == times.keys(), "different native cases")
    return limits, times


def decisions(groups, limits):
    """Score the first report. Show later decision changes within each client separately."""
    first = {arm: [] for arm in CLIENTS}
    changed = Counter(dict.fromkeys(CLIENTS, 0))
    for (name, ms), answer in limits.items():
        if answer is None:
            continue
        for arm in CLIENTS:
            x, y = [votes.TLE if row["worker_ns"] > ms * 1_000_000 else votes.AC
                    for row in groups[name][arm]]
            first[arm].append((answer, x))
            changed[arm] += x != y
    return dict(excluded=len(limits) - len(first["base"]), repeat_changes=changed,
                between=sum(a != b for a, b in zip(first["base"], first["plus"], strict=True)),
                **{arm: votes.tally(pairs) for arm, pairs in first.items()})


def score():
    frozen, specs = model.read_model(), cases()
    limits, _ = references(specs)
    results, hosts = {}, set()
    for cpu in CPUS:
        data = read(cpu)
        groups = checked(data, cpu, specs, frozen)
        results[cpu] = dict(summarize(groups), decisions=decisions(groups, limits))
        hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
    require(len(hosts) == 1, "different entry machines")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=CLIENTS,
                registration=REGISTRATION, launches=4 * len(CPUS) * len(specs), cpus=results)


def command_line(description, panel, report, *, register=False, cohorts=None):
    parser = argparse.ArgumentParser(description=description)
    if register:
        parser.add_argument("--register", type=Path)
    if cohorts:
        parser.add_argument("--cohort", choices=cohorts, help="input set to capture")
    parser.add_argument("--capture", type=Path)
    cpus = sorted({cpu for p in cohorts.values() for cpu in p.cpus}) if cohorts else panel.cpus
    parser.add_argument("--cpu", type=int, choices=cpus)
    for name in ("drrun", *panel.clients):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if cohorts:
        key = vars(args).pop("cohort")
        if (key is None) != (args.capture is None):
            parser.error("specify the input set and capture path together")
        if key:
            panel = cohorts[key]
            if args.cpu not in panel.cpus:
                parser.error(f"expected one of {panel.cpus} for {key}")
    capture_args = [v for k, v in vars(args).items() if k != "register"]
    if register and args.register:
        if any(v is not None for v in capture_args) or args.register.exists():
            parser.error("register separately, using a new path")
        with TemporaryDirectory() as tmp:
            specs = panel.prepare(Path(tmp))
        require(model.fingerprint(specs) == panel.registration, "different paired inputs")
        revision.write(args.register, specs)
    elif all(v is None for v in capture_args):
        print(json.dumps(report(), indent=2, allow_nan=False))
    elif any(v is None for v in capture_args):
        parser.error("capture requires a new file, CPU, drrun and both clients")
    else:
        clients = {k: getattr(args, k).resolve() for k in panel.clients}
        capture(args.cpu, args.drrun.resolve(), clients, args.capture, panel)


if __name__ == "__main__":
    command_line(__doc__, ENTRY, score)
