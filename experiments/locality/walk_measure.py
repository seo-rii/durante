"""Shared acquisition and replay for the CPU comparison studies."""
import argparse
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise, product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import benchmark, default_model as model, device_metrics, revision
from .trial_meter import (ADDRESS, ARITHMETIC, BRANCHES, CURSORS, DEPTH, DISPATCH, FEEDBACK, FOOTPRINT, LAYOUT,
                          OVERLAP, PHASE,
                          RECURRENCE, RESIDENT, ROTATION, TRAFFIC, TRAVERSAL, WRITEBACK,
                          TIMER_BINARY, TIMER_SOURCE,
                          build_timer, timer_fields, timer_owner)
from collect import require, uint

HERE = model.HERE
CPUS = (0, 2)
# Only the base reproduces the installed client with its source note.
# These bare binaries have no trusted worker identity.
CONTROL = "c3795e647699d47d955f0438094c031fe72df73ad2f8a0fc3a2454c554359eef"
EXPANDED = "0b595ad87a14e20e9124ec0e61e99607d5935ef330a4d1b402d378f59274902a"
RESTART = "e1a790e18659cb47754083a5d9f087227b6c6baf02ad3b4795c93022f403d6a9"
REPAIRED = "fb1c090d7ef174aa7d86cfd9e9cc5af1b045a89c072f888dcc11fce1f497d2f0"
COMBINED = "188e4281b081a196a5b95444bf8cee97781c8097d3b3d22cf9c8fba4b8a549d3"
ADAPTIVE = "3b50d68b24a4df06b2b22df6fe42eab425de35e873030bd39dcd1ff255e40cdd"
UNIFIED = "b4974a13d260f76d8434b6d81e348e6827204f852020652899e55a1be17b70a2"
BALANCED = "c4bdfc64a61f5bfe200d7e61a7cff1df1a6a37d07b915c50dae843c91eef1f8f"


def prepare(root, files, commands, samples, **dimensions):
    sources = {}
    for name in files:
        data = (HERE / name).read_bytes()
        (root / name).write_bytes(data)
        sources[name] = benchmark.sha(data)
    builds = {}
    for name, cmd in commands.items():
        subprocess.run([*cmd, "-o", name], cwd=root, check=True)
        builds[name] = dict(command=cmd, binary=benchmark.sha((root / name).read_bytes()))
    inputs, cases = {}, {}
    for label, text, answer in samples:
        require(label not in inputs, "duplicate input")
        digest = benchmark.sha(answer)
        inputs[label] = dict(stdin=benchmark.sha(text), stdout=digest, size=len(text))
        for name in commands:
            cases[name + "/" + label] = benchmark.Case(root / name, text, digest)
    return dict(sources=sources, builds=builds, samples=inputs, **dimensions), cases


def solver_commands(name, methods):
    """Build both methods with the same toolchains. Only the second defines its switch."""
    ordinary, alternate = methods
    require(ordinary != alternate and alternate.isidentifier(), "invalid solver pair")
    commands = {}
    for method in methods:
        flag = ["-D" + alternate.upper()] if method == alternate else []
        commands[f"gcc-{method}"] = ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
                                     *flag, name + ".cpp"]
    for method in methods:
        flag = ["--cfg", alternate] if method == alternate else []
        commands[f"rust-{method}"] = ["rustc", "--edition", "2024", "-O", "-Dwarnings", *flag, name + ".rs"]
    return commands


def solver_comparisons(timings, methods, sizes, orders):
    """Compare one axis at a time in the two-method, two-distribution studies."""
    first, second = methods
    a, b = orders
    compilers = ("gcc", "rust")
    builds = tuple(f"{c}-{m}" for c, m in product(compilers, methods))

    def paired(toolchains):
        cases = ((f"{c}-{first}/{n}/{o}", f"{c}-{second}/{n}/{o}")
                 for c, n, o in product(toolchains, sizes, orders))
        return contrasts(timings, cases, choices=True)

    inputs = ((f"{k}/{n}/{a}", f"{k}/{n}/{b}") for k, n in product(builds, sizes))
    adjacent = ((f"{k}/{n}/{o}", f"{k}/{m}/{o}") for k, (n, m), o in product(builds, pairwise(sizes), orders))
    return dict(methods=paired(compilers), by_compiler={c: paired([c]) for c in compilers},
                orders=contrasts(timings, inputs), sizes=contrasts(timings, adjacent))


def schedule(cpu, native, cases):
    """Swap both the case and within-pair orders on the second core."""
    require(cpu in CPUS, "unexpected capture CPU")
    metered = []
    for repeat in (0, 1):
        for i, name in list(enumerate(cases))[::-1 if repeat else 1]:
            arms = ("plus", "base") if (i + repeat) % 2 else ("base", "plus")
            metered.extend((name, k) for k in arms)
    if cpu == CPUS[1]:
        native = native[::-1]
        mid = len(metered) // 2
        metered = metered[:mid][::-1] + metered[mid:][::-1]
    return native + metered


def four_build_schedule(cpu, builds, samples, *, legacy_order=False):
    """Balance positions and ordered neighbors in two Williams squares per input."""
    require(len(builds) == len(set(builds)) == 4, "expected four distinct builds")
    inputs = sorted(("/".join(map(str, s)) for s in samples), key=model.fingerprint)
    require(inputs and len(inputs) == len(set(inputs)), "empty or duplicate inputs")
    native = []
    for r in range(8):
        order = (0, 1, 3, 2) if r < 4 else (2, 3, 1, 0)
        shift = r if legacy_order else r % len(inputs)
        for name in inputs[shift:] + inputs[:shift]:
            for i in order:
                native.append((builds[(i + r) % 4] + "/" + name, "native"))
    cases = [key for key, _ in native[:len(inputs) * len(builds)]]
    return schedule(cpu, native, cases)


def contrasts(timings, pairs, *, choices=False):
    rows = [device_metrics.contrast(timings[a], timings[b]) for a, b in pairs]
    total = device_metrics.summary(rows, choices=choices)
    metrics = dict(n=total["n"], pairs=[(row["first"], row["second"]) for row in rows],
                   stable=total["stable"], error=total["durante"]["worse_of_two"],
                   thresholds=device_metrics.slowdowns(rows, keys=("durante",)))
    if choices:
        metrics["first"] = device_metrics.first_runs(rows, choices=True)
    return metrics


@dataclass(frozen=True)
class Study:
    inputs: Path
    archive: Path
    registration: str
    digest: str
    clients: dict
    commands: dict
    prepare: Callable
    schedule: Callable
    labels: Callable
    comparisons: Callable
    isolated_timer: bool = False
    timer_seconds: int = 5

    def plan(self):
        data = revision.read(self.inputs)
        require(model.fingerprint(data) == self.registration, "different registered inputs")
        for name, digest in data["sources"].items():
            require(benchmark.sha((HERE / name).read_bytes()) == digest, "different solver source")
        require({k: v["command"] for k, v in data["builds"].items()} == self.commands, "different command")
        return data

    def register(self, out):
        with TemporaryDirectory() as tmp:
            plan, cases = self.prepare(Path(tmp))
            for case in cases.values():
                run = subprocess.run([case.binary], input=case.stdin, capture_output=True, check=True, timeout=20)
                require(not run.stderr and benchmark.sha(run.stdout) == case.stdout_sha256, "wrong oracle result")
            revision.write(out, plan)
            print(model.fingerprint(plan))

    def capture(self, cpu, drrun, clients, out):
        personality = int(Path("/proc/self/personality").read_text(), 16)
        require(os.sched_getaffinity(0) == {cpu} and not personality & 0x40000, "pin CPU and enable ASLR")
        frozen = model.read_model()
        core = drrun.parent.parent / "lib64/release/libdynamorio.so"
        require(benchmark.sha(drrun.read_bytes()) == frozen["engine"]["drrun"]
                and benchmark.sha(core.read_bytes()) == frozen["engine"]["core"], "unexpected runtime")
        require({k: benchmark.sha(p.read_bytes()) for k, p in clients.items()} == self.clients
                and len({len(str(p)) for p in clients.values()}) == 1, "unexpected clients or path lengths")
        host = benchmark.overhead.host_identity(cpu)
        header = dict(cpu=cpu, machine=host["cpu"]["model name"], kernel=host["kernel"], aslr_disabled=False,
                      registration=self.registration, clients=self.clients, model=model.FROZEN_SHA256, clock=True,
                      options=benchmark.CLIENT, child_env=benchmark.overhead.CHILD_ENV)
        rows = []
        with TemporaryDirectory() as tmp:
            plan, cases = self.prepare(Path(tmp))
            require(model.fingerprint(plan) == self.registration, "different build or stdin")
            exe = None
            if self.isolated_timer:
                exe = build_timer(Path(tmp), seconds=self.timer_seconds)
                header.update(timer_fields(self.timer_seconds))
            for name, arm in self.schedule(cpu):
                enabled = arm != "native"
                row = benchmark.measure(name, cases[name], "v15" if enabled else "native", drrun,
                                        {"v15": clients.get(arm)}, enabled,
                                        timeout=self.timer_seconds if exe else 20, timer=exe)
                rows.append(dict(row, arm=arm, stdout_sha256=cases[name].stdout_sha256))
        data = dict(meta=header, rows=rows)
        revision.write(out, data)
        print(cpu, len(rows), model.fingerprint(data), file=sys.stderr)

    def checked(self, run, cpu, plan, frozen):
        meta = run["meta"]
        if self.isolated_timer:
            fields = timer_fields(self.timer_seconds)
            require(all(type(meta.get(k)) is type(v) and meta[k] == v for k, v in fields.items()),
                    "different launch method")
            meta = {k: v for k, v in meta.items() if k not in fields}
        require(set(run) == {"meta", "rows"} and set(meta) == {
            "cpu", "machine", "kernel", "aslr_disabled", "registration", "clients", "model", "clock", "options",
            "child_env",
        } and all(isinstance(meta[k], str) and meta[k] for k in ("machine", "kernel"))
                and uint(meta["cpu"], "CPU number") == cpu and meta["aslr_disabled"] is False and meta["clock"] is True
                and meta["registration"] == self.registration and meta["clients"] == self.clients
                and meta["model"] == model.FROZEN_SHA256 and meta["options"] == benchmark.CLIENT
                and meta["child_env"] == benchmark.overhead.CHILD_ENV, "different guard protocol")
        rows = {}
        for (name, arm), row in zip(self.schedule(cpu), run["rows"], strict=True):
            _, label = name.split("/", 1)
            require(row["case"] == name and row["arm"] == arm
                    and row["stdout_sha256"] == plan["samples"][label]["stdout"]
                    and uint(row["cpu_ns"], "CPU") > 0 and row["cpu_ns"] % 1000 == 0
                    and uint(row["wall_ns"], "wall") > 0,
                    "invalid guarded walk measurement")
            group = rows.setdefault(name, dict(native=[], base=[], plus=[]))
            fields = {"case", "arm", "cpu_ns", "wall_ns", "stdout_sha256"}
            if self.isolated_timer:
                fields.update(("user_us", "system_us", "peak_kib"))
                require(fields <= row.keys() and
                        1000 * (uint(row["user_us"], "user") + uint(row["system_us"], "system")) == row["cpu_ns"],
                        "different child CPU total")
                uint(row["peak_kib"], "peak")
            if arm == "native":
                require(set(row) == fields, "metered reference")
                group[arm].append(row["cpu_ns"])
            else:
                require(set(row) == fields | {"instructions", "locality", "activity", "rep_locality",
                                             "movs_bytes", "stos_bytes", "movs_entries", "stos_entries"}
                        and row["activity"]["version"] == 2, "incomplete measurement")
                if "instructions" in plan["samples"][label]:
                    require(uint(row["instructions"], "instructions") == plan["samples"][label]["instructions"]
                            and row["movs_bytes"] == row["stos_bytes"] == 0, "different instruction oracle")
                work = model.features(dict(row, arm="v15"))
                estimate = model.estimate_ns(work, frozen)
                group[arm].append(dict(ns=estimate, work=row["instructions"] + row["movs_bytes"] + row["stos_bytes"],
                                       serial=row["locality"]["serial_pairs"], far=row["locality"]["serial_far"],
                                       load_delay_x4=row["activity"]["load_delay_x4"], cpu_ns=row["cpu_ns"]))
        return rows

    def score(self, runs):
        frozen, plan = model.read_model(), self.plan()
        groups = [self.checked(run, cpu, plan, frozen) for run, cpu in zip(runs, CPUS, strict=True)]
        require(len({(r["meta"]["kernel"], r["meta"]["machine"]) for r in runs}) == 1, "different host")
        return self.score_groups(groups, sum(len(run["rows"]) for run in runs))

    def score_groups(self, groups, launches):
        """Score validated per-core measurements paired with their native observations."""
        problem = self.inputs.name.removeprefix("guard-").removesuffix("-inputs.json.gz")
        results = dict(authority="diagnostic_only", launches=launches, arms={})
        for arm in self.clients:
            timings, costs, spread = {}, [], []
            for name in self.labels():
                pair = []
                for group in groups:
                    readings = group[name]
                    ref, trials = readings["native"], readings[arm]
                    samples = [t["ns"] for t in trials]
                    costs.extend(t["cpu_ns"] for t in trials)
                    spread.append(device_metrics.factor(Fraction(samples[0], samples[1]), 1))
                    pair.append(dict(case=name, references=ref, estimates=samples, work=trials[0]["work"],
                                     spec=dict(problem=problem), first=trials[0]))
                timings[name] = pair

            absolute = device_metrics.spread(
                max(device_metrics.factor(Fraction(2 * trial["estimates"][0],
                                                  model.native.twice_median(trial["references"])), 1)
                    for trial in pair) for pair in timings.values())
            results["arms"][arm] = dict(cpu_ns=sum(costs), absolute=absolute, repeat=device_metrics.spread(spread),
                                         **self.comparisons(timings), timings=timings)
        return results

    def registered_score(self):
        data = revision.read(self.archive)
        require(model.fingerprint(data) == self.digest, "different guard measurements")
        return self.score(data)


def command_line(study, description, *, expanded=None):
    parser = argparse.ArgumentParser(description=description)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--register", type=Path, help="regenerate the case registration")
    action.add_argument("--capture", type=Path, help="measure the two clients on both CPUs")
    for option in ("base", "plus", "drrun"):
        parser.add_argument("--" + option, type=Path)
    if expanded:
        parser.add_argument("--expanded", action="store_true", help="repeat with the extended client")
    args = parser.parse_args()
    if expanded and args.expanded:
        study = expanded
    if args.register:
        study.register(args.register)
    elif args.capture:
        if not all((args.base, args.plus, args.drrun)) or args.capture.exists():
            parser.error("supply both clients, drrun and a fresh output path")
        previous = os.sched_getaffinity(0)
        owner = timer_owner() if study.isolated_timer else nullcontext()
        with TemporaryDirectory() as tmp, owner:
            runs = []
            try:
                for cpu in CPUS:
                    os.sched_setaffinity(0, {cpu})
                    path = Path(tmp) / str(cpu)
                    libraries = {k: getattr(args, k).resolve() for k in study.clients}
                    study.capture(cpu, args.drrun.resolve(), libraries, path)
                    runs.append(revision.read(path))
            finally:
                os.sched_setaffinity(0, previous)
        result = study.score(runs)
        revision.write(args.capture, runs)
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        print(json.dumps(study.registered_score(), indent=2, allow_nan=False))
