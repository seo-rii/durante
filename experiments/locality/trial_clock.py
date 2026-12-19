"""Measure native child CPU independently of the size of the Python collector."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, TemporaryFile

from . import benchmark, default_model as model, revision, trial_replay as replay
from collect import require, uint

SOURCE = replay.trial.TIMER_SOURCE
BINARY = replay.trial.TIMER_BINARY
PANELS = {"development": replay.STUDIES, "transfer": replay.TRANSFER}
PINS = {
    "transfer": {
        0: "32384ecc7cb1cb6413caefb9e67d0e7c4c16a986404c88c4928b62da4c034a2d",
        2: "52393e5b888a3857ecb99efd6b2f47982424c514358e8be83ae07dfa25c03293",
    },
    "development": {
        0: "6cdbd1d1519ad00343467a205b1fa8a2d4d99dfc59b7f84f1936ac6b90ed4927",
        2: "580eaa16502eab66601d679328cf297617184ee4b20e1746da04674fdef5df7d",
    },
}
CPUS = replay.trial.CPUS
overhead = benchmark.overhead


def schedule(study, cpu, paired):
    """Keep original native order. Alternate which launch method runs first per case."""
    require(cpu in CPUS, "unexpected CPU")
    visits = Counter()
    for name, arm in study.schedule(cpu):
        if arm != "native":
            continue
        if paired:
            reverse = (visits[name] + CPUS.index(cpu)) % 2
            for launch in ("timer", "direct")[::-1 if reverse else 1]:
                yield name, launch
        else:
            yield name, "timer"
        visits[name] += 1


def measure(case, launch, exe, path):
    require(launch in ("timer", "direct"), "unexpected launcher")
    with TemporaryFile() as data:
        data.write(case.stdin)
        data.seek(0)
        if launch == "timer":
            run = overhead.run_sample(exe, path, [case.binary], stdin=data)
            require(run["pid"] != run["launcher"]["pid"], "launcher charged as child")
        else:
            run = overhead.run_timed([case.binary], timeout=20, stdin=data)
    require(not overhead.process_error(run), "failed child measurement")
    digest = benchmark.sha(run["stdout"])
    require(digest == case.stdout_sha256, "wrong answer")
    m = run["metrics"]
    return dict(stdout_sha256=digest, user_us=round(m["user_seconds"] * 1e6),
                system_us=round(m["system_seconds"] * 1e6), wall_ns=round(m["wall_seconds"] * 1e9),
                peak_kib=m["peak_rss_kib"])


def capture(suite, cpu):
    require(cpu in CPUS and os.sched_getaffinity(0) == {cpu}, "pin CPU")
    require(not int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "enable ASLR")
    host = overhead.host_identity(cpu)
    meta = dict(cpu=cpu, kernel=host["kernel"], machine=host["cpu"]["model name"],
                source=SOURCE, timer=BINARY, aslr_disabled=False, child_env=overhead.CHILD_ENV)
    panels = {}
    with TemporaryDirectory() as tmp:
        exe = replay.trial.build_timer(Path(tmp))
        for name, study in PANELS[suite].items():
            rows = []
            with TemporaryDirectory() as work:
                plan, cases = study.prepare(Path(work))
                require(model.fingerprint(plan) == study.registration, "different native inputs")
                for i, (label, launch) in enumerate(schedule(study, cpu, suite == "transfer")):
                    result = measure(cases[label], launch, exe, Path(work) / f"usage-{i}")
                    rows.append(dict(case=label, launch=launch, **result))
            panels[name] = dict(registration=study.registration, rows=rows)
    return dict(suite=suite, meta=meta, panels=panels)


def validate_panel(panel, study, cpu, paired):
    plan = study.plan()
    require(set(panel) == {"registration", "rows"} and panel["registration"] == study.registration,
            "different native panel")
    results = defaultdict(lambda: defaultdict(list))
    order = list(schedule(study, cpu, paired))
    require(len(panel["rows"]) == len(order), "missing native launch")
    for (name, launch), row in zip(order, panel["rows"], strict=True):
        sample = plan["samples"][name.split("/", 1)[1]]
        require(set(row) == {"case", "launch", "stdout_sha256", "user_us", "system_us", "wall_ns", "peak_kib"}
                and row["case"] == name and row["launch"] == launch and row["stdout_sha256"] == sample["stdout"],
                "different command or answer")
        user, system = (uint(row[k], k) for k in ("user_us", "system_us"))
        require(0 < user + system <= (1 << 64) // 1000 and uint(row["wall_ns"], "wall_ns") > 0,
                "invalid native time")
        uint(row["peak_kib"], "peak_kib")
        results[launch][name].append((user + system) * 1000)
    return results


def validate(suite, data, cpu):
    require(data.keys() == {"suite", "meta", "panels"} and data["suite"] == suite and
            data["panels"].keys() == PANELS[suite].keys(), "different clock suite")
    meta = data["meta"]
    require(meta.keys() == {"cpu", "kernel", "machine", "source", "timer", "aslr_disabled", "child_env"}
            and cpu in CPUS and uint(meta["cpu"], "CPU") == cpu and meta["aslr_disabled"] is False
            and all(isinstance(meta[k], str) and meta[k] for k in ("kernel", "machine"))
            and meta["timer"] == BINARY and meta["source"] == SOURCE
            and meta["child_env"] == overhead.CHILD_ENV, "different launch metadata")
    return {name: validate_panel(data["panels"][name], study, cpu, suite == "transfer")
            for name, study in PANELS[suite].items()}


def read(suite, cpu):
    p = model.HERE / f"trial-clock-{suite}-cpu{cpu}.json.gz"
    data = revision.read(p)
    require(model.fingerprint(data) == PINS[suite][cpu], "different clock capture")
    return data


def replace_references(panel, times):
    """Carry over only raw measurements, pair definitions and meter costs."""
    arms = {}
    for arm, old in panel["arms"].items():
        labels = old["timings"].keys()
        require(len(times) == len(CPUS) and all(t.keys() == labels for t in times), "missing case")
        new = {}
        for label, rows in old["timings"].items():
            pair = []
            for row, t in zip(rows, times, strict=True):
                require(row["case"] == label and len(row["references"]) == len(t[label]),
                        "different native rounds")
                pair.append(dict(row, references=t[label]))
            new[label] = pair
        axes = {k: dict(pairs=v["pairs"]) for k, v in old.items() if isinstance(v, dict) and "pairs" in v}
        arms[arm] = dict(cpu_ns=old["cpu_ns"], timings=new, **axes)
    return dict(arms=arms)


def score(suite, *, launch="timer", original=None):
    require(launch == "timer" or (suite == "transfer" and launch == "direct"), "missing launcher")
    if original is None:
        original = replay.transfer_score() if suite == "transfer" else replay.registered_score()
    require(original["panels"].keys() == PANELS[suite].keys(), "different study")
    raw = [read(suite, cpu) for cpu in CPUS]
    refs = [validate(suite, d, cpu) for d, cpu in zip(raw, CPUS, strict=True)]
    panels = {}
    total = 0
    for name, study in PANELS[suite].items():
        initial = revision.read(study.archive)
        require(model.fingerprint(initial) == study.digest, "different client source")
        for old, new in zip(initial, raw, strict=True):
            require(all(old["meta"][key] == new["meta"][key] for key in ("machine", "kernel", "cpu")),
                    "different host")
        timings = [t[name][launch] for t in refs]
        panels[name] = replace_references(original["panels"][name], timings)
        total += sum(len(row) for t in timings for row in t.values())
    return dict(authority="diagnostic_only", candidate=original["candidate"], launcher=launch,
                panels=panels, native_launches=total,
                aggregate={arm: replay.summary(panels, arm) for arm in ("base", "plus")})


def impact():
    """Paired raw differences in microseconds across all transfer case/core/rounds."""
    result = {}
    for cpu in CPUS:
        data = read("transfer", cpu)
        validate("transfer", data, cpu)
        for name, panel in data["panels"].items():
            rows = panel["rows"]
            pairs = []
            for a, b in zip(rows[::2], rows[1::2], strict=True):
                require(a["case"] == b["case"], "different case in launcher pair")
                pairs.append({r["launch"]: r for r in (a, b)})
            result[f"{name}/{cpu}"] = dict(
                pairs=len(pairs), **{key: median(p["direct"][key] - p["timer"][key] for p in pairs)
                                     for key in ("user_us", "system_us", "peak_kib")},
                cpu_us=median(sum(p["direct"][key] - p["timer"][key] for key in ("user_us", "system_us"))
                              for p in pairs))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=PANELS)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--cpu", type=int, choices=CPUS)
    parser.add_argument("--direct", action="store_true", help="replay the paired Python launch")
    args = parser.parse_args()
    if args.capture:
        if args.cpu is None or args.direct or args.capture.exists():
            parser.error("supply --cpu and an unused capture path without --direct")
        with replay.trial.timer_owner():
            data = capture(args.suite, args.cpu)
        validate(args.suite, data, args.cpu)
        revision.write(args.capture, data)
        print(model.fingerprint(data))
        return
    if args.cpu is not None or args.direct and args.suite != "transfer":
        parser.error("use --cpu for capture only and --direct for transfer only")
    result = score(args.suite, launch="direct" if args.direct else "timer")
    if args.suite == "transfer":
        result["paired_differences"] = impact()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
