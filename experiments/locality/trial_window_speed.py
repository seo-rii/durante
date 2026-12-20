"""Check a branch arithmetic shortcut on all 48 problems with selected submission limits."""
from collections import defaultdict
from itertools import chain
from statistics import median

from . import default_model as model, trial_counters, trial_entry as entry, trial_run
from . import trial_window_replay as windows
from collect import require

CLIENTS = dict(base=trial_run.BACKPORT_LOOP_ROWS, plus="6a896c8ac116ac7e00a5d0adbabcbad8ae5640eab41f580d2bfbfc10a25615ed")
PINS = {
    1: "27b9a52a831ebf9874adc278a05eed5f4c51c9f2d6f7b8137a5c3fd1cd454a77",
    3: "345dac6d95ad6fe4ead15005b5fe6b392ce65b914a70ffe0da6ed04fa857fd94",
}


def cases(root=None):
    """Rebuild the original binaries if requested. Never execute an archived request."""
    _, specs = windows.registered()
    selected = [dict(name=s["case"], binary=s["binary_sha256"], stdin=s["input_sha256"],
                     stdout=s["expected_sha256"]) for s in specs]
    selected.sort(key=lambda s: s["name"])
    require(model.fingerprint(selected) == PANEL.registration, "different shortcut registration")
    if root is not None:
        names = {s["name"] for s in selected}
        require([s for s in entry.cases(root) if s["name"] in names] == selected,
                "different shortcut programs or inputs")
    return selected


PANEL = entry.Panel(CLIENTS, "afa0cb9709a2db5f2da05ad625f36f29827009b14cba796ace87c8e7f7fcae9a",
                    prepare=cases, cpus=(1, 3))


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus, "unregistered shortcut CPU")
    return trial_counters.pinned(f"window-speed-cpu{cpu}.json.gz", PINS[cpu])


def changes(pairs, grids):
    """Apply each original and additional deadline once, including the common maximum."""
    comparisons = flips = 0
    for a, b in pairs:
        require(a["case"] == b["case"], "different paired inputs")
        grid = grids[a["case"].split("/", 1)[0]]
        low, high = sorted((a["worker_ns"], b["worker_ns"]))
        comparisons += len(grid)
        flips += sum(low <= ms * 1_000_000 < high for ms in grid)
    return dict(comparisons=comparisons, flips=flips)


def score():
    specs = cases()
    selection, _ = windows.registered()
    extra = selection["grids"]
    grids = {key: set(batch.deadlines).union(extra[key]) for key, batch, _ in windows.panels(extra)}
    frozen = model.read_model()
    cpus, hosts = {}, set()
    merged = {s["name"]: {arm: [] for arm in CLIENTS} for s in specs}
    for cpu in PANEL.cpus:
        raw = read(cpu)
        groups = entry.checked(raw, cpu, specs, frozen, PANEL)
        hosts.add((raw["meta"]["machine"], raw["meta"]["kernel"]))
        for name, arms in groups.items():
            for key, values in arms.items():
                merged[name][key].extend(values)
        between = chain.from_iterable(zip(a["base"], a["plus"], strict=True) for a in groups.values())
        within = chain.from_iterable(a.values() for a in groups.values())
        cpus[cpu] = dict(cost=entry.cost(groups), between=changes(between, grids), within=changes(within, grids))
    require(len(hosts) == 1, "different shortcut hosts")
    problems = defaultdict(dict)
    for name, arms in merged.items():
        problems[name.split("/", 1)[0]][name] = arms
    require(problems.keys() == grids.keys(), "different shortcut problems")
    detail = {name: entry.cost(group) for name, group in sorted(problems.items())}
    ratios = [v["ratio"] for v in detail.values()]
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                clients=CLIENTS, registration=PANEL.registration, launches=4 * len(cpus) * len(specs),
                cpus=cpus, combined=entry.cost(merged), problems=len(detail), by_problem=detail,
                faster_problems=sum(v < 1 for v in ratios), median_problem_ratio=median(ratios))


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, score)
