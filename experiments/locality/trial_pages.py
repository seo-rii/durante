"""Replay the same executable, input and deadlines under two process page policies."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from . import (default_model as model, page_backing, revision, trial_indexed, trial_limits as limits,
               trial_short, walk_measure as trial)
from collect import require


BATCH = limits.DENSITY
PINS = {
    "default": {
        0: "4e5323bf9f8a54067c30fe5d8f23c3f8f21e032bd4e99a2b7332f63712fac491",
        2: "ddc39c5d48b3c1965f6c4a5fe342316795771d5824edf62131225774936477c0",
    },
    "small": {
        0: "9c3c56754dae4e9a8bce0acdcc987bded6fa3264dff04af898c2ea05bf1bfa27",
        2: "7d366150d795bd6adc4e2bf2172d4efc51f3ca797d0f766558a80be2139ad94b",
    },
}


def validate(data, mode, cpu, specs):
    require(mode in PINS and type(cpu) is int and cpu in trial.CPUS
            and set(data) == {"policy", "run"}
            and model.exact_object(data["policy"], dict(policy=mode, disabled=int(mode == "small"),
                                                        cpu=cpu, host="[always] madvise never")),
            "unexpected process policy or CPU")
    limits.validate(data["run"], cpu, specs, deadlines=BATCH.deadlines)


def read(mode, cpu, specs):
    data = revision.read(model.HERE / f"page-{mode}-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[mode][cpu], "different page policy capture")
    validate(data, mode, cpu, specs)
    return data["run"]


def agreed(runs, specs, seen):
    cells = limits.vote_cells(runs, specs, deadlines=BATCH.deadlines)
    for run in runs:
        for group in run["rows"]:
            for row in group["trials"]:
                receipt = row["receipt"]["sse_sha256"]
                require(receipt not in seen, "reused receipt across policies")
                seen.add(receipt)
    return {key: cell["cpu0"][1] for key, cell in cells.items()
            if len(set(cell["cpu0"][1:] + cell["cpu2"][1:])) == 1}


def direction(left, right, *, clear=False):
    """Return the common winner only if both CPUs agree at the requested margin."""
    a, b = (5, 4) if clear else (1, 1)
    if all(x < y and x * a <= y * b for x, y in zip(left, right, strict=True)):
        return -1
    if all(y < x and y * a <= x * b for x, y in zip(left, right, strict=True)):
        return 1
    return 0


def contrast(specs, votes, clocks):
    first, second = (votes[m] for m in PINS)
    shared = first.keys() & second.keys()
    changed = [dict(case=specs[i]["case"], limit_ms=ms, default=first[i, ms], small=second[i, ms])
               for i, ms in sorted(shared) if first[i, ms] != second[i, ms]]
    # An estimate can cover x and y within a factor of 1.30 only when
    # [x/1.30, 1.30*x] and [y/1.30, 1.30*y] intersect.
    incompatible = {}
    for spec in specs:
        name = spec["case"]
        if all(name in clocks[m] for m in PINS):
            bad = [cpu for cpu, x, y in zip(trial.CPUS, *(clocks[m][name] for m in PINS), strict=True)
                   if max(x, y) * 100 > min(x, y) * 169]
            if bad:
                incompatible[name] = bad
    flipped = []
    for left, right in zip(specs[::2], specs[1::2], strict=True):
        x, y = left["case"], right["case"]
        if not all(x in clocks[m] and y in clocks[m] for m in PINS):
            continue
        rows = [(clocks[m][x], clocks[m][y]) for m in PINS]
        if direction(*rows[0]) * direction(*rows[1]) < 0:
            flipped.append(dict(left=x, right=y, clear=all(direction(*r, clear=True) for r in rows)))
    return dict(shared=len(shared), changed=changed, incompatible_130=incompatible, flipped=flipped)


def score():
    specs = limits.registered(BATCH)
    direct = [trial_short.read(cpu) for cpu in trial.CPUS]
    panels = {name: replace(study, clients=trial_short.CLIENTS).score([r[name] for r in direct])
              for name, study in BATCH.studies.items()}
    summaries, votes, clocks, seen = {}, {}, {}, set()
    for mode in PINS:
        runs = [read(mode, cpu, specs) for cpu in trial.CPUS]
        votes[mode] = agreed(runs, specs, seen)
        group = trial_indexed.votes(BATCH, panels, receipts=runs)
        summaries[mode] = trial_indexed.combine([group])
        clocks[mode] = {f"{problem}/{label}": [row["target_x2"] for row in pair]
                        for (problem, label), pair in group["clocks"].items()}
    data = revision.read(page_backing.ARCHIVE)
    require(model.fingerprint(data) == page_backing.PIN, "different page backing archive")
    return dict(authority="diagnostic_only", clients=trial_short.CLIENTS, receipts=len(seen),
                policies=summaries, worker_ns_x2=clocks, comparison=contrast(specs, votes, clocks),
                backing=page_backing.score(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, help="directory from capture_long.sh --density-default or --density-small")
    parser.add_argument("--policy", choices=PINS)
    parser.add_argument("--cpu", type=int, choices=trial.CPUS)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if any(v is not None for v in vars(args).values()):
        if None in vars(args).values() or args.archive.exists():
            parser.error("provide the capture directory, policy, CPU and a new archive path")
        data = dict(policy=json.loads((args.pack / "page-policy.json").read_text()),
                    run=revision.read(args.pack / "trial-limits-replay.json.gz"))
        validate(data, args.policy, args.cpu, limits.registered(BATCH))
        revision.write(args.archive, data)
        result = dict(policy=data["policy"], sha256=model.fingerprint(data))
    else:
        result = score()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
