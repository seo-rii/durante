"""Compare adjacent sizes within the same Atlas executable, input regime and worker.

The primary comparison uses tiers 0 through 3. Tiers 4 and 5 were in
training. All 32 executables are known. Endpoints recur across adjacent
ratios, so the 768 fresh comparisons are not 768 independent observations.
"""
from collections import defaultdict
from fractions import Fraction
from itertools import pairwise
from statistics import median

from . import archive_panel, atlas_inputs, atlas_repeats, default_model as model, native_panel
from collect import require, uint


# Sorted [case, ELF hash, stdin hash, tier, regime index] from the eight
# pinned manifests. verify_manifests checks the case suffix encoding and
# increasing input lengths so replay needs no separate metadata archive.
LAYOUT = "cee7c58e92df410768447b1ed7a8aacb5397882af6c3a2414ea8323937569150"
SOLVER = ("problem", "source_sha256", "binary_sha256")


def coordinates(name):
    stem, _, suffix = name.rpartition("-")
    require(stem and len(suffix) == 2 and suffix.isascii() and suffix.isdecimal() and int(suffix) < 48,
            "invalid Atlas size variant")
    return divmod(int(suffix), 8)


def verify_manifests(root):
    """Optional provenance replay using the original Atlas directory."""
    blobs = [(root / "manifests" / f"new-{i:02d}.json").read_bytes() for i in range(8)]
    native_panel.frozen(b"".join(bytes.fromhex(native_panel.sha(b)) for b in blobs), native_panel.MANIFESTS["atlas"])
    layout, curves = [], defaultdict(list)
    for blob in blobs:
        for r in model.decode_report(blob)["rows"]:
            if r["language"] not in ("CPP20", "RUST2024"):
                continue
            tier, slot = coordinates(r["case_id"])
            binary = r["artifact_digests"]["Main"]
            require(r["variant"] == 8 * tier + slot and r["tier"] == tier, "different Atlas tier")
            layout.append([r["case_id"], binary, r["input_sha256"], tier, slot])
            curves[binary, r["regime"]].append((tier, slot, r["input_bytes"]))
    require(len(curves) == 256 and model.fingerprint(sorted(layout)) == LAYOUT, "different Atlas layout")
    for curve in curves.values():
        tiers, slots, sizes = zip(*sorted(curve))
        require(tiers == tuple(range(6)) and len(set(slots)) == 1 and all(a < b for a, b in pairwise(sizes)),
                "changed Atlas regime or non-increasing input sizes")
    return LAYOUT


def groups(rows, labels):
    """Check the already computed atlas_replay.partition against its exact 1,006 overlaps."""
    fields = (*model.native.IDENTITY, "shard", "expected_sha256")
    require(model.fingerprint([{k: r[k] for k in fields} for r in rows]) == atlas_inputs.REFERENCE,
            "different Atlas reference")
    training = archive_panel.exclusions(model.HERE)
    layout, prior, disjoint = [], [], []
    curves = defaultdict(dict)
    for row, label in zip(rows, labels, strict=True):
        binary, stdin = row["binary_sha256"], row["input_sha256"]
        if label == "reused":
            prior.append((binary, stdin))
        else:
            require(label == row["panel"] and stdin not in training["input_sha256"], "wrong fresh Atlas input")
            if all(row[k] not in training[k] for k in SOLVER):
                disjoint.append(row)
        if row["panel"] != "new":
            continue
        tier, slot = coordinates(row["case"])
        layout.append([row["case"], binary, stdin, tier, slot])
        curve = curves[binary, slot]
        require(tier not in curve and (tier >= 4) == (label == "reused") == (stdin in training["input_sha256"])
                and all(row[k] in training[k] for k in SOLVER), "different Atlas training split")
        curve[tier] = row
    require(model.fingerprint(sorted(prior)) == atlas_repeats.INTERSECTION and len(disjoint) == 27
            and model.fingerprint(sorted(layout)) == LAYOUT and len(curves) == 256, "wrong Atlas comparison set")
    for curve in curves.values():
        require(set(curve) == set(range(6)) and all(len({r[k] for r in curve.values()}) == 1
                for k in (*SOLVER, "language", "shard")), "missing size or changed solver or worker")
    return list(curves.values()), disjoint


def ratio(a, b, x, y):
    """Return the relative error of (y/x) against the native median ratio (B/A)."""
    require(len(a) == len(b) == 7 and all(uint(n, "time") > 0 for n in (*a, *b, x, y)), "invalid Atlas times")
    before, after = median(a), median(b)
    left, right = y * before, x * after
    ordered = None
    if max(a) < min(b) or max(b) < min(a):
        ordered = (y - x) * (after - before) > 0
    return Fraction(abs(left - right), right), ordered


def errors(values):
    values = sorted(values)
    n = len(values)
    return dict(n=n, median_pct=round(float(100 * median(values)), 2),
                p95_pct=round(float(100 * values[(95 * n - 1) // 100]), 2),
                within_20pct=sum(5 * v <= 1 for v in values), within_30pct=sum(10 * v <= 3 for v in values))


def summary(points):
    stable = [ok for _, ok in points if ok is not None]
    return dict(errors(v for v, _ in points), stable_order=len(stable), correct_order=sum(stable))


def score(rows, frozen, labels):
    """Use one ordinary estimate per endpoint and preserve the registered tier direction."""
    require(model.fingerprint(frozen) == model.FROZEN_SHA256, "different Atlas prices")
    curves, disjoint = groups(rows, labels)

    def estimate(row):
        return model.estimate_ns(model.features(row), frozen)

    by_tier, by_problem = defaultdict(list), defaultdict(list)
    for curve in curves:
        predictions = [estimate(curve[i]) for i in range(6)]
        for i, (x, y) in enumerate(pairwise(predictions)):
            point = ratio(curve[i]["gce_samples_ns"], curve[i + 1]["gce_samples_ns"], x, y)
            by_tier[i].append(point)
            if i < 3:
                by_problem[curve[i]["problem"]].append(point)

    # These legacy cases are single-input checks. None of the size curves
    # has a problem, source or executable absent from training.
    targets = [median(r["gce_samples_ns"]) for r in disjoint]
    held = errors(Fraction(abs(estimate(r) - target), target) for r, target in zip(disjoint, targets, strict=True))
    held_binaries = {r["binary_sha256"] for r in disjoint}
    held.update(problems=len({r["problem"] for r in disjoint}), binaries=len(held_binaries))
    problems = {k: summary(v) for k, v in sorted(by_problem.items())}
    complete = {key: sum(v[key] == v["n"] for v in problems.values()) for key in ("within_20pct", "within_30pct")}
    return dict(curves=len(curves), known_binaries=len({c[0]["binary_sha256"] for c in curves}),
                curves_disjoint_from_training=sum(c[0]["binary_sha256"] in held_binaries for c in curves),
                all=summary([p for values in by_tier.values() for p in values]),
                fresh=summary([p for values in by_problem.values() for p in values]),
                fresh_by_problem=problems, fresh_problems_all=dict(n=len(problems), **complete),
                by_transition={f"{i}_to_{i + 1}": summary(v) for i, v in by_tier.items()},
                crossing_into_training=summary(by_tier[3]), both_training=summary(by_tier[4]),
                single_inputs_disjoint_from_training=held)
