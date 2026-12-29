"""Time a single executable with source imports and checked-hash Python bytecode."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

from . import (benchmark, default_model as model, revision, trial_counters, trial_elf_cost as elf, trial_entry as entry,
               trial_guard_pairs as study, trial_run as cli)
from collect import require


GROUP = "price-flow"
ARMS = ("source", "cached")
PYTHON = "3.11.2"
PINS = {
    1: "e1c29606602e63b9859afb9612f13cc9495e0b81601960069c365f7c39dc22ee",
    3: "1485d0f777e180418c57660f160ea0e1fd901e2a94ba0267bf274f333b21d0c2",
}
TREES = {
    "source": "402658f74c64348994563191596bcb6c972aacb0812a7203ee9cf822f786f57d",
    "cached": "73c497907c8a44c65574a62cab017765b4f9076edcffc6190b67dcd7241f93a1",
}


def schedule(cpu):
    """Run every input individually and in a batch of eight for each build."""
    jobs = []
    for item in elf.jobs():
        if item["group"] != GROUP:
            continue
        for cases in elf.commands(item, "separate"):
            build = cases[0]["name"].split("/")[1]
            problem, label = item["name"].split("/", 1)
            jobs.append(dict(name=f"{problem}/{build}/{label}", cases=cases))
    require(len(jobs) == len({j["name"] for j in jobs}) == 72 and
            study.PANELS[GROUP].registration == elf.study.PANELS[GROUP].registration,
            "different bytecode comparison inputs")
    for item, order in entry.schedule(jobs, cpu, replace(entry.ENTRY, cpus=elf.CPUS)):
        for arm in order:
            yield item, "source" if arm == "base" else "cached"


def protocol(cpu, frozen):
    return dict(cpu=cpu, aslr_disabled=False, limit_ms=elf.LIMIT, jobs=1, python=PYTHON,
                registration=study.PANELS[GROUP].registration, trees=TREES,
                drrun=frozen["engine"]["drrun"], core=cli.BACKPORT_CORE, manifest=cli.BACKPORT_MANIFEST,
                client=cli.BACKPORT_GUARD, model=model.FROZEN_SHA256, prlimit=benchmark.PRLIMIT_SHA256)


def verify_trees(root):
    """Pin both complete import trees, including the interpreter-specific bytecode files."""
    for arm in ARMS:
        tree = root / arm
        files = {str(path.relative_to(tree)): cli.digest(path) for path in tree.rglob("*") if path.is_file()}
        require(model.fingerprint(files) == TREES[arm], "different CLI source or bytecode")


def capture(cpu, drrun, client, root, trees, dest, *, progress=None):
    require(type(cpu) is int and cpu in elf.CPUS and os.sched_getaffinity(0) == {cpu} and
            not int(Path("/proc/self/personality").read_text(), 16) & 0x40000 and not dest.exists(),
            "use a new path, pin one registered CPU and enable ASLR")
    frozen = model.read_model()
    require(sys.version.split()[0] == PYTHON and sys.implementation.cache_tag == "cpython-311"
            and not sys.flags.optimize and sys.pycache_prefix is None, "different Python interpreter")
    require(cli.digest(client) == cli.BACKPORT_GUARD and benchmark.verified_prlimit() and
            cli.verified_core(drrun, frozen["engine"], cli.BACKPORT_GUARD) == cli.BACKPORT_CORE,
            "different CLI installation")
    verify_trees(trees)
    host = benchmark.overhead.host_identity(cpu)
    meta = dict(protocol(cpu, frozen), machine=host["cpu"]["model name"], kernel=host["kernel"])
    specs = study.cases(GROUP)
    files = {s[k] for s in specs for k in ("binary", "stdin")}
    outputs = {s["stdout"] for s in specs}
    require(all(cli.digest(root / name) == name for name in files) and
            all(cli.digest(root / (name + ".out")) == name for name in outputs), "different CLI files")
    launches = list(schedule(cpu))
    rows = []
    for i, (item, arm) in enumerate(launches, 1):
        base = (trees / arm).resolve()
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(base), str(base / "tests"))))
        command = elf.invoke(drrun, client, root, item["cases"], env=env)
        elf.check_command(command, item["cases"], cpu, frozen, candidate=cli.BACKPORT_GUARD)
        rows.append(dict(case=item["name"], arm=arm, command=command))
        if progress:
            progress(i, len(launches))
    verify_trees(trees)
    data = dict(meta=meta, rows=rows)
    revision.write(dest, data)
    return model.fingerprint(data)


def checked(data, cpu, seen):
    meta = data["meta"]
    frozen = model.read_model()
    host = {field: meta.get(field) for field in ("machine", "kernel")}
    require(data.keys() == {"meta", "rows"} and all(type(v) is str and v for v in host.values())
            and model.exact_object(meta, dict(protocol(cpu, frozen), **host)), "different bytecode protocol")
    order = list(schedule(cpu))
    require(len(data["rows"]) == len(order), "incomplete bytecode schedule")
    rows = []
    for record, (item, arm) in zip(data["rows"], order, strict=True):
        require(record.keys() == {"case", "arm", "command"} and record["case"] == item["name"]
                and record["arm"] == arm, "different bytecode order")
        metrics = elf.observation([record["command"]], [item["cases"]], cpu, frozen, seen,
                                  candidate=cli.BACKPORT_GUARD)
        rows.append(dict(case=item["name"], arm=arm, **metrics))
    return rows


def score():
    require(tuple(PINS) == elf.CPUS, "incomplete bytecode pins")
    reports, hosts, seen = {}, set(), set()
    for cpu in elf.CPUS:
        data = trial_counters.pinned(f"import-cost-cpu{cpu}.json.gz", PINS[cpu])
        rows = checked(data, cpu, seen)
        hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
        reports[cpu] = {label: elf.comparison([r for r in rows if len(r["projections"]) == n], arms=ARMS)
                        for label, n in (("one_input", 1), ("eight_inputs", 8))}
    require(len(hosts) == 1 and len(seen) == 576, "different bytecode host or launch count")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, client=cli.BACKPORT_GUARD,
                model_sha256=model.FROZEN_SHA256, cpus=elf.CPUS, limit_ms=elf.LIMIT, python=PYTHON, reports=reports)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
