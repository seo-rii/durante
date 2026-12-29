"""Compare separate CLI commands with one invocation on four trusted executables."""
from collections import defaultdict
from dataclasses import replace
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

from . import (benchmark, default_model as model, revision, trial_counters, trial_entry as entry,
               trial_run as cli, trial_stride_pairs as study)
from collect import require, uint


GROUPS = ("ids-steps", "price-flow", "depot-zone")
CPUS = (1, 3)
LIMIT = 32
PINS = {
    1: "de9de9c5462addeb39f30e30c19e1ed54f1aa36b1d7f5a6beba884ac87258c69",
    3: "05b4f54225da19c466b8a95738b325bea4d0d5d760c1f5da796ba332aeb9ae4c",
}


def jobs():
    """Compare four builds on identical files, with one input or the entire set."""
    items = []
    for key in GROUPS:
        specs = study.cases(key)
        require(model.fingerprint(specs) == study.PANELS[key].registration, "different CLI registration")
        problems = defaultdict(list)
        for spec in specs:
            problems[spec["name"].split("/", 1)[0]].append(spec)
        require(len(problems) == 2, "different CLI problems")
        for problem, rows in problems.items():
            builds = list(dict.fromkeys(s["binary"] for s in rows))
            files = list(dict.fromkeys((s["stdin"], s["stdout"]) for s in rows))
            require(len(builds) == 4 and len(files) == 8 and
                    [(s["binary"], (s["stdin"], s["stdout"])) for s in rows] ==
                    [(b, f) for b in builds for f in files], "different CLI files or build order")
            items.append(dict(name=problem + "/all", group=key, cases=rows))
            for i in range(8):
                label = rows[i]["name"].split("/", 2)[2]
                items.append(dict(name=problem + "/" + label, group=key, cases=rows[i::8]))
    require(len({s["name"] for s in items}) == 54, "repeated CLI comparison")
    return items


def schedule(cpu):
    panel = replace(entry.ENTRY, cpus=CPUS)
    for item, order in entry.schedule(jobs(), cpu, panel):
        for arm in order:
            yield item, "separate" if arm == "base" else "batch"


def commands(item, arm):
    rows = item["cases"]
    width = len(rows) if arm == "batch" else len(rows) // 4
    return [rows[i:i + width] for i in range(0, len(rows), width)]


def protocol(cpu, frozen):
    return dict(cpu=cpu, aslr_disabled=False, limit_ms=LIMIT, jobs=1,
                registrations={k: study.PANELS[k].registration for k in GROUPS},
                drrun=frozen["engine"]["drrun"], core=cli.BACKPORT_CORE, manifest=cli.BACKPORT_MANIFEST,
                client=cli.BACKPORT_REMAP, model=model.FROZEN_SHA256, prlimit=benchmark.PRLIMIT_SHA256)


def elapsed():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round(usage.ru_utime * 1e6), round(usage.ru_stime * 1e6)


def invoke(drrun, client, root, specs, *, env=None):
    args = [sys.executable, "-B", "-S", "-P", "-m", "experiments.locality.trial_run",
            "--drrun", drrun, "--client", client, "--limit-ms", str(LIMIT)]
    for i, build in enumerate(dict.fromkeys(s["binary"] for s in specs)):
        args.extend(["--also-elf" if i else "--elf", root / build])
    for stdin, stdout in dict.fromkeys((s["stdin"], s["stdout"]) for s in specs):
        args.extend(["--case", root / stdin, root / (stdout + ".out")])
    user, system = elapsed()
    start = time.monotonic_ns()
    result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True, env=env)
    wall = time.monotonic_ns() - start
    finish_user, finish_system = elapsed()
    return dict(wall_ns=wall, user_us=finish_user - user, system_us=finish_system - system,
                rows=[json.loads(line) for line in result.stdout.splitlines()])


def check_guest(row, spec, cpu, frozen, *, candidate):
    counters, metered = row["counters"], row["metered"]
    require(counters.keys() == set(trial_counters.FIELDS) and
            metered.keys() == {"launcher", "wall_ns", "cpu_ns", "user_us", "system_us", "peak_kib"} and
            metered["launcher"] == "direct", "different CLI counters or launcher")
    require(uint(metered["wall_ns"], "wall") and uint(metered["peak_kib"], "peak") and
            uint(metered["cpu_ns"], "CPU") ==
            1000 * (uint(metered["user_us"], "user") + uint(metered["system_us"], "system")) > 0,
            "invalid guest time")
    values = dict(counters, arm="v15", case="local", **metered)
    result = cli.simulate(values, frozen, LIMIT, candidate=candidate)
    hashes = dict(elf=spec["binary"], stdin=spec["stdin"], stdout=spec["stdout"],
                  drrun=frozen["engine"]["drrun"], core=cli.BACKPORT_CORE, timer=None,
                  prlimit=benchmark.PRLIMIT_SHA256)
    require(model.exact_object(row, dict(result, sha256=hashes, cpu=cpu, metered=metered, counters=counters)),
            "different CLI result or file identity")


def check_command(command, specs, cpu, frozen, *, candidate=cli.BACKPORT_REMAP):
    rows = command["rows"]
    require(command.keys() == {"wall_ns", "user_us", "system_us", "rows"} and len(rows) == len(specs),
            "incomplete CLI output")
    for row, spec in zip(rows, specs, strict=True):
        check_guest(row, spec, cpu, frozen, candidate=candidate)
    command_ns = 1000 * (uint(command["user_us"], "user") + uint(command["system_us"], "system"))
    require(command_ns >= sum(r["metered"]["cpu_ns"] for r in rows) and
            uint(command["wall_ns"], "wall") >= sum(r["metered"]["wall_ns"] for r in rows),
            "command shorter than its serial guests")


def capture(cpu, drrun, client, root, dest, *, progress=None):
    require(type(cpu) is int and cpu in CPUS and os.sched_getaffinity(0) == {cpu} and
            not int(Path("/proc/self/personality").read_text(), 16) & 0x40000 and not dest.exists(),
            "use a new path, pin one registered CPU and enable ASLR")
    frozen = model.read_model()
    require(cli.digest(client) == cli.BACKPORT_REMAP and benchmark.verified_prlimit() and
            cli.verified_core(drrun, frozen["engine"], cli.BACKPORT_REMAP) == cli.BACKPORT_CORE,
            "different CLI installation")
    host = benchmark.overhead.host_identity(cpu)
    meta = dict(protocol(cpu, frozen), machine=host["cpu"]["model name"], kernel=host["kernel"],
                python=sys.version.split()[0])
    launches = list(schedule(cpu))
    files = {s[k] for item, _ in launches for s in item["cases"] for k in ("binary", "stdin")}
    outputs = {s["stdout"] for item, _ in launches for s in item["cases"]}
    require(all(cli.digest(root / name) == name for name in files) and
            all(cli.digest(root / (name + ".out")) == name for name in outputs), "different CLI files")
    rows = []
    for i, (item, arm) in enumerate(launches, 1):
        records = []
        for specs in commands(item, arm):
            command = invoke(drrun, client, root, specs)
            check_command(command, specs, cpu, frozen)
            records.append(command)
        rows.append(dict(case=item["name"], arm=arm, commands=records))
        if progress:
            progress(i, len(launches))
    data = dict(meta=meta, rows=rows)
    revision.write(dest, data)
    return model.fingerprint(data)


def checked(data, cpu, seen):
    frozen = model.read_model()
    meta = data["meta"]
    host = {field: meta.get(field) for field in ("machine", "kernel", "python")}
    require(set(data) == {"meta", "rows"} and all(type(v) is str and v for v in host.values())
            and model.exact_object(meta, dict(protocol(cpu, frozen), **host)), "different CLI protocol")
    order = list(schedule(cpu))
    require(len(data["rows"]) == len(order), "incomplete CLI schedule")
    result = []
    for record, (item, arm) in zip(data["rows"], order, strict=True):
        batches = commands(item, arm)
        require(record.keys() == {"case", "arm", "commands"} and record["case"] == item["name"]
                and record["arm"] == arm and len(record["commands"]) == len(batches),
                "different CLI schedule or grouping")
        metrics = observation(record["commands"], batches, cpu, frozen, seen, candidate=cli.BACKPORT_REMAP)
        result.append(dict(case=item["name"], arm=arm, **metrics))
    return result


def observation(commands_seen, batches, cpu, frozen, seen, *, candidate):
    """Check the serial guest records before subtracting their time from the command total."""
    wall = command_cpu = guest_cpu = 0
    predictions = []
    for command, specs in zip(commands_seen, batches, strict=True):
        check_command(command, specs, cpu, frozen, candidate=candidate)
        digest = model.fingerprint(command)
        require(digest not in seen, "repeated CLI observation")
        seen.add(digest)
        wall += command["wall_ns"]
        command_cpu += (command["user_us"] + command["system_us"]) * 1000
        for r in command["rows"]:
            guest_cpu += r["metered"]["cpu_ns"]
            predictions.append(r["worker_projection"]["estimated_cpu_ns"])
    return dict(commands=len(batches), wall_ns=wall, cpu_ns=command_cpu, metered_ns=guest_cpu,
                projections=predictions)


def comparison(rows, *, arms=("separate", "batch")):
    """Pair the two repetitions of each arm within the same CPU and case."""
    first, second = arms
    by_case = defaultdict(lambda: {first: [], second: []})
    for row in rows:
        by_case[row["case"]][row["arm"]].append(row)
    totals = {}
    for arm in arms:
        items = [r for r in rows if r["arm"] == arm]
        totals[arm] = {k: sum(r[k] for r in items) for k in ("commands", "wall_ns", "cpu_ns", "metered_ns")}
        totals[arm]["guests"] = sum(len(r["projections"]) for r in items)
    require(by_case and all(len(pair[first]) == len(pair[second]) == 2 for pair in by_case.values()),
            "unbalanced CLI comparison")
    faster = {}
    for field in ("wall_ns", "cpu_ns", "metered_ns"):
        faster[field] = sum(sum(r[field] for r in pair[second]) < sum(r[field] for r in pair[first])
                            for pair in by_case.values())
    same, cross, repeats, between = 0, 0, 0, 0
    for pair in by_case.values():
        for a, b, x, y in zip(*(r["projections"] for r in pair[first] + pair[second]), strict=True):
            same += (a == x) + (b == y)
            between += 2
            for ms in (1 << bit for bit in range(12)):
                cutoff = ms * 1_000_000
                cross += ((a > cutoff) != (x > cutoff)) + ((b > cutoff) != (y > cutoff))
                repeats += ((a > cutoff) != (b > cutoff)) + ((x > cutoff) != (y > cutoff))
    return dict(groups=len(by_case), totals=totals, faster=faster, pairs=between, equal_estimates=same,
                changed_decisions=cross, changed_on_repeat=repeats)


def score():
    require(tuple(PINS) == CPUS, "incomplete CLI pins")
    reports = {}
    hosts, seen = set(), set()
    for cpu in CPUS:
        data = trial_counters.pinned(f"elf-cost-cpu{cpu}.json.gz", PINS[cpu])
        rows = checked(data, cpu, seen)
        hosts.add(tuple(data["meta"][k] for k in ("machine", "kernel", "python")))
        reports[cpu] = {name: comparison([r for r in rows if len(r["projections"]) == n])
                        for name, n in (("one_input", 4), ("eight_inputs", 32))}
    require(len(seen) == 1080 and len(hosts) == 1, "different CLI launch count or host")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, client=cli.BACKPORT_REMAP,
                model_sha256=model.FROZEN_SHA256, cpus=CPUS, limit_ms=LIMIT, reports=reports)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
