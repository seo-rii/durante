"""Pair one fixed-layout replay on another logical CPU with revision.json.gz.

Run-to-run noise and scheduling can also change work. This comparison cannot
isolate a CPU effect or establish repeatability on other machines.
"""
import argparse
import json
from pathlib import Path

from . import contest, default_model as model, limit_stability, revision
from collect import require, uint


ARCHIVE = model.HERE / "cross-cpu.json.gz"
PANELS = ("fresh", "refine", "independent", "contest")
HOSTS = ("fresh", "refine", "validation")
THREADS = ("parallel-", "concurrent-", "thread-")
RAW = (*model.native.BASE, "locality", "activity", *model.native.REP_FIELDS)
UNITS = (*model.KEYS, *model.native.REP_LOCALITY)


def _panels(data):
    _, development, external, deadlines, _ = revision.validate(data)
    return dict({k: [r for r in development if r["panel"] == k] for k in ("fresh", "refine")},
                independent=external, contest=deadlines)


def _contract(meta):
    refs = dict(zip(meta["panels"], meta["reference_sha256"], strict=True))
    return dict(meta, panels=list(PANELS), reference_sha256=[refs[k] for k in PANELS])


def pack(data):
    """Validate a full second revision capture and retain only the repeated panels."""
    observations = {k: [revision.compact(r, r) for r in rows] for k, rows in _panels(data).items()}
    return dict(meta=_contract(data["meta"]), hosts={k: data["hosts"][k] for k in HOSTS},
                observations=observations, observations_sha256=model.fingerprint(observations))


def _attach(first, panels, repeat):
    require(set(repeat) == {"meta", "hosts", "observations", "observations_sha256"}
            and model.fingerprint(repeat["meta"]) == model.fingerprint(_contract(first["meta"]))
            and set(repeat["hosts"]) == set(HOSTS) and set(repeat["observations"]) == set(PANELS)
            and model.fingerprint(repeat["observations"]) == repeat["observations_sha256"],
            "changed repeat contract or observations")
    hosts = first["hosts"]
    for k in HOSTS:
        a, b = hosts[k], repeat["hosts"][k]
        require(set(b) == set(a) and uint(b["cpu"], "cpu") != a["cpu"]
                and all(b[f] == a[f] == hosts["validation"][f] for f in ("model", "kernel")),
                "expected same CPU model and kernel on a different logical CPU")
    result = {}
    for k, rows in panels.items():
        result[k] = revision.attach(rows, repeat["observations"][k])
        require(result[k] != rows, "reused entire capture for " + k)
    return result


def _changes(a, b, frozen):
    x, y = model.features(a), model.features(b)
    # Compare all 22 units, even those with zero price in this frozen model.
    priced = any(model.priced_units(x, k) != model.priced_units(y, k) for k in UNITS)
    ns = model.estimate_ns(x, frozen)
    delta = abs(model.estimate_ns(y, frozen) - ns)
    return (a["problem"].startswith(THREADS), any(a[k] != b[k] for k in RAW),
            a["instructions"] != b["instructions"], priced, delta, 100 * delta / ns)


def _summary(changes):
    _, raw, instructions, priced, ns, pct = zip(*changes)
    return dict(n=len(ns), raw_changed=sum(raw), instructions_changed=sum(instructions),
                priced_work_changed=sum(priced), estimate_changed=sum(d > 0 for d in ns),
                max_ns=max(ns), max_pct=round(max(pct), 5))


def score(first, repeat):
    """Compare a full revision archive to a packed repeat with the same frozen prices."""
    before = _panels(first)
    after = _attach(first, before, repeat)
    frozen = model.read_model()
    changes = {k: [_changes(a, b, frozen) for a, b in zip(before[k], after[k], strict=True)]
               for k in PANELS}
    pairs = [d for group in changes.values() for d in group]
    runs = [before["contest"], after["contest"]]
    limits = limit_stability.compare(runs, [contest.decisions(rows, frozen) for rows in runs])
    return dict(client=repeat["meta"]["client"], model_sha256=model.fingerprint(frozen),
                cpus={k: [first["hosts"][k]["cpu"], repeat["hosts"][k]["cpu"]] for k in HOSTS},
                panels={k: _summary(v) for k, v in changes.items()},
                single_thread=_summary([d for d in pairs if not d[0]]),
                multithread=_summary([d for d in pairs if d[0]]),
                contest={k: limits[k] for k in ("requests", "distinct_cpu_limits", "crossings")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, default=revision.ARCHIVE)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--pack", type=Path, help="full second revision capture")
    args = parser.parse_args()
    data = pack(revision.read(args.pack)) if args.pack else revision.read(args.archive)
    result = score(revision.read(args.first), data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2))
