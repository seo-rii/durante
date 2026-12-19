"""Compare a frozen ordinary or candidate estimate with two native clocks on identical cases.

Use speed ratios across inputs of one ELF or across solvers on one input.
One constant change of clock speed on any device cancels. All contrasts are
descriptive and may share cases. Only completed native runs enter the timings.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
import json
from statistics import median

from . import crossover_replay as crossover, default_model as model, device_historical, native_clocks, revision, sapphire
from collect import require, uint


LONG = "98559ad5e9f6c6ce265b9c900a41220f5b6e767b8183965483d2e25ff100b8c4"
CLOCKS = "fca56399662ab0587fbf7d7e783a65c079fdc9dd3750a61fe3140aa65fa70c0e"


def long_inputs(development, frozen):
    """Milan is part of calibration. Reuse the very same estimate on Intel."""
    rows = [r for r in development if r["panel"] == "long"]
    require(model.fingerprint(rows) == LONG, "changed long measurements")
    peers = {r["case"]: r for r in sapphire.validate(revision.read(sapphire.ARCHIVE))}
    result = []
    for row in rows:
        peer = peers.pop(row["case"], None)
        require(peer and all(row[k] == peer[k] for k in model.native.IDENTITY), "different long registration")
        result.append(dict(peer, estimate=model.estimate_ns(model.features(row), frozen),
                           boundary="aonohako_wait_rusage", peer=peer["sapphire_samples_ns"]))
    require(not peers, "incomplete long registration")
    return result


def solver_inputs(*, ordinary=True):
    """Match the registered wait4 boundaries. Only the ordinary study needs the crossover.

    The crossover's local worker times include a different launch. Its limited
    votes and rescaled estimates are also excluded from this speed comparison.
    """
    specs = native_clocks.registered()
    if ordinary:
        data = crossover.read_capture(crossover.ARCHIVE, crossover.ARCHIVE_PINS)
        rows, _ = crossover.checked_rows(data, specs, offset=crossover.worker.CROSSOVER_START,
                                        count=crossover.worker.CROSSOVER_COUNT,
                                        ordinary=crossover.ORDINARY, native=crossover.NATIVE)
    clocks = revision.read(native_clocks.ARCHIVE)
    require(model.fingerprint(clocks) == CLOCKS, "changed native clock measurements")
    native_clocks.score(clocks)  # Check the full schedule, stdout, CPU accounting and request identities.
    result = []
    for spec, clock in zip(specs, clocks["rows"], strict=True):
        require(spec["case"] == clock["case"], "different solver registration")
        boundary = crossover.transfer.launch_boundary(spec)
        # Direct exec on Milan already had ASLR disabled before the timed child.
        arm = {"wait4 direct exec": "fixed", "wait4 with setarch": "setarch"}[boundary]
        samples = [native_clocks.direct_ns(t["receipt"]) for t in clock["trials"] if t["arm"] == arm]
        result.append(dict(spec, boundary=boundary, peer=samples))
    if ordinary:
        for item, row in zip(result, rows, strict=True):
            require(row["case"] == item["case"], "different solver registration")
            item["estimate"] = row["estimates"][0]
    return result


def factors(triples):
    """Symmetric multiplicative errors. Retain exact ratios up to JSON conversion."""
    def summary(values):
        ordered = sorted(values)
        return dict(median=float(median(ordered)), p95=float(ordered[(95 * len(ordered) - 1) // 100]),
                    worst=float(ordered[-1]))

    def error(a, b):
        return Fraction(max(a, b), min(a, b))

    def outside(d, a, b):
        low, high = sorted((a, b))
        return max(Fraction(1), Fraction(low, d), Fraction(d, high))

    return dict(durante_milan=summary(error(d, a) for d, a, b in triples),
                durante_peer=summary(error(d, b) for d, a, b in triples),
                milan_peer=summary(error(a, b) for d, a, b in triples),
                outside_native_range=summary(outside(d, a, b) for d, a, b in triples))


def order(pairs, margin):
    """Both CPUs must put every fast trial below every slow trial, with the specified gap."""
    def direction(a, b):
        return int((100 + margin) * max(a) < 100 * min(b)) - int((100 + margin) * max(b) < 100 * min(a))

    def example(fast, slow):
        def ratio(key):
            return model.native.twice_median(slow[key]) / model.native.twice_median(fast[key])
        return dict(milan_faster=fast["case"], milan_slower=slow["case"],
                    milan_ratio=ratio("gce_samples_ns"), peer_ratio=ratio("peer"),
                    durante_ratio=slow["estimate"] / fast["estimate"])

    agree = tied = 0
    inversions, conflicts = [], []
    for left, right in pairs:
        a = direction(left["gce_samples_ns"], right["gce_samples_ns"])
        b = direction(left["peer"], right["peer"])
        if not a or not b:
            continue
        fast, slow = (left, right) if a > 0 else (right, left)
        if a != b:
            conflicts.append(example(fast, slow))
        elif fast["estimate"] < slow["estimate"]:
            agree += 1
        elif fast["estimate"] == slow["estimate"]:
            tied += 1
        else:
            inversions.append(example(fast, slow))
    inversions.sort(key=lambda x: min(x["milan_ratio"], x["peer_ratio"]), reverse=True)
    stable = agree + tied + len(inversions)
    return dict(stable=stable, correct=agree, tied=tied, inversions=len(inversions),
                native_disagreement=len(conflicts), unresolved=len(pairs) - stable - len(conflicts),
                inversion_examples=inversions[:3], disagreement_examples=conflicts[:3])


def compare(rows, same):
    """One vote per unordered contrast. Keep singleton groups in the absolute errors."""
    require(same in ("input_sha256", "binary_sha256"), "unknown contrast")
    groups, times = defaultdict(list), {}
    for row in rows:
        key = row["binary_sha256"], row["input_sha256"]
        require(key not in times, "duplicate ELF and stdin")
        milan, peer = row["gce_samples_ns"], row["peer"]
        require(milan and peer and all(uint(n, "CPU time") > 0 for n in (*milan, *peer))
                and uint(row["estimate"], "prediction") > 0, "missing positive measurement")
        # Twice each time preserves the exact median of an even-sized sample.
        times[key] = (2 * row["estimate"], model.native.twice_median(milan), model.native.twice_median(peer))
        groups[row["problem"], row["boundary"], row[same]].append(row)
    pairs, ratios = [], []
    for group in groups.values():
        if same == "input_sha256":
            require(len({r["expected_sha256"] for r in group}) == 1, "different expected answers")
        for x, y in combinations(group, 2):
            pairs.append((x, y))
            a, b = (times[r["binary_sha256"], r["input_sha256"]] for r in (x, y))
            ratios.append(tuple(Fraction(i, j) for i, j in zip(a, b, strict=True)))
    return dict(cases=len(rows), groups=len(groups), groups_with_pairs=sum(len(g) > 1 for g in groups.values()),
                pairs=len(pairs), absolute=factors(times.values()), speed=factors(ratios) if ratios else None,
                order=order(pairs, 0), order_10pct=order(pairs, 10))


def panel(rows, same, *, exclude=(), training_sources=()):
    result = dict(all=compare(rows, same),
                  by_problem={p: compare([r for r in rows if r["problem"] == p], same)
                              for p in sorted({r["problem"] for r in rows})})
    if exclude:
        held = [r for r in rows if r["input_sha256"] not in exclude]
        result["without_source_anchor_inputs"] = compare(held, same)
        result["without_anchor_inputs_or_training_sources"] = compare(
            [r for r in held if r["source_sha256"] not in training_sources], same)
    if len({r["boundary"] for r in rows}) > 1:
        result["by_boundary"] = {b: compare([r for r in rows if r["boundary"] == b], same)
                                 for b in sorted({r["boundary"] for r in rows})}
    return result


def registration(rows, training):
    keys = ("source_sha256", "binary_sha256", "input_sha256")
    known = {k: {r[k] for r in training} for k in keys}
    trained = {(r["binary_sha256"], r["input_sha256"]) for r in training}
    overlap = {k: sum(r[k] in known[k] for r in rows) for k in keys}
    overlap["elf_and_input"] = sum((r["binary_sha256"], r["input_sha256"]) in trained for r in rows)
    repeats = {name: dict(Counter(str(len(r[field])) for r in rows))
               for name, field in (("milan", "gce_samples_ns"), ("peer", "peer"), ("milan_repeat", "peer_samples_ns"))
               if field in rows[0]}
    return dict(cases=len(rows), distinct={k: len({r[k] for r in rows}) for k in keys},
                rows_overlapping_training=overlap, repeats=repeats)


def solver_score(solvers, training):
    # A source study's calibration designation is independent of the frozen
    # model's training set. Exclude siblings sharing stdin for the stricter split.
    anchors = [r for r in solvers if r.get("original_split") in ("training", "calibration")]
    splits = dict(exclude={r["input_sha256"] for r in anchors},
                  training_sources={r["source_sha256"] for r in training})
    boots = [dict(r, peer=r["peer_samples_ns"]) for r in solvers]
    return dict(reference="Milan wait4 vs matched local EPYC 7B12 and a separate Milan repeat.",
                registration=registration(solvers, training),
                source_anchors=dict(rows=dict(Counter(r["original_split"] for r in anchors)),
                                    inputs=len(splits["exclude"])),
                milan_rome=panel(solvers, "input_sha256", **splits),
                milan_boots=panel(boots, "input_sha256", **splits))


def registered_score():
    frozen = model.read_model()
    training, development, *_ = revision.validate(revision.read())
    long = long_inputs(development, frozen)
    solvers = solver_inputs()
    return dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen),
                scale="Unscaled symmetric factors. Speed uses ratios. Absolute uses times. P95 uses nearest rank.",
                scope="Completed runs only. Pairs can reuse cases. No deadline verdicts are inferred.",
                order="Both CPUs separate all trials in the same direction. A 10% gap requires slow > 1.1 * fast.",
                same_elf=dict(reference="Aonohako worker on Milan and Sapphire Rapids. Milan is training data.",
                              registration=registration(long, training),
                              **panel(long, "binary_sha256")),
                same_input=solver_score(solvers, training))


def solver_indices(solvers, historical):
    """Match the full registration, including source, expected stdout and both Milan boots."""
    index = {r["case"]: i for i, r in enumerate(historical)}
    require(len(index) == len(historical), "duplicate historical case")
    indices = []
    for row in solvers:
        require(row["case"] in index, "missing historical solver")
        i = index[row["case"]]
        expected = {k: v for k, v in row.items() if k not in ("boundary", "peer")}
        original = {k: v for k, v in historical[i].items() if k == "case" or k not in device_historical.FIELDS}
        require(model.fingerprint(expected) == model.fingerprint(original), "different solver identity or clocks")
        indices.append(i)
    require(len(set(indices)) == len(indices), "duplicate solver case")
    return indices


def candidate_score(name):
    """Use the two registered direct passes independently, including each paired control."""
    # The candidate registry also imports the ordinary study that calls this module.
    from . import device_candidates

    require(name in device_candidates.PINS, "unknown candidate")
    client, _, digest = device_candidates.PINS[name]
    frozen = model.read_model()
    data = revision.read(model.HERE / f"{name}-historical.json.gz")
    require(model.fingerprint(data) == digest, "different historical measurements")
    historical = device_historical.checked(data, frozen, client, cpu=3)
    training, development, *_ = revision.validate(revision.read())
    long = [r for r in development if r["panel"] == "long"]
    # This 654-case archive excludes the Milan / Sapphire Rapids registration.
    keys = {(r["binary_sha256"], r["input_sha256"]) for r in historical}
    require(model.fingerprint(long) == LONG
            and keys.isdisjoint((r["binary_sha256"], r["input_sha256"]) for r in long),
            "changed long registration coverage")
    solvers = solver_inputs(ordinary=False)
    indices = solver_indices(solvers, historical)
    direct = []
    for batch in data["rows"]:
        scores = {}
        for arm, rows in batch.items():
            measured = [dict(spec, estimate=model.estimate_ns(model.features(rows[i]), frozen))
                        for spec, i in zip(solvers, indices, strict=True)]
            scores[arm] = solver_score(measured, training)
        direct.append(scores)
    return dict(authority="diagnostic_only", candidate=name, meta=data["meta"], historical_sha256=digest,
                same_elf=dict(registered=len(long), measured=0), direct=direct)


if __name__ == "__main__":
    from . import device_candidates

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", choices=device_candidates.PINS,
                        help="score each paired direct pass on the shared historical solver inputs")
    args = parser.parse_args()
    report = candidate_score(args.candidate) if args.candidate else registered_score()
    print(json.dumps(report, indent=2, allow_nan=False))
