"""Compare two complete Milan wait_rusage acquisitions of each repeated request.

Atlas's 512 training rows reuse the very same seven readings. Only the
remaining 494 pairs have a second registered series. The 176 expanded and
transfer inputs also contributed to the frozen prices.
"""
from statistics import median

from . import atlas_inputs, corpus_transfer, default_model as model, independent, mixed_transfer
from . import parallel, peer, reference_screen, revision, size_transfer, validation
from collect import require, uint


# Sorted (ELF, stdin) intersection with atlas_replay.previous(). The second
# digest is the independent projection of Atlas reference/repeat-reference-cases.json
# onto [request SHA, old_median_ns, current_median_ns] for the 494 matches.
INTERSECTION = "1ac168e204c5f7821317e457c480bc653aeef6f907b01ccd8615dc652839bda3"
MEDIANS = "87a04b176cbff29a1801e45eba6647be0fb1d7b48d248c845fbbdd5ae10131ce"
TRAINING = ("expanded", "transfer")


def _project(rows, fields, expected):
    labels = [{k: r[k] for k in fields} for r in rows]
    require(model.fingerprint(labels) == expected, "different Atlas comparison registration")
    return labels


def earlier():
    """Read pinned native labels only, independent of local client revisions."""
    native = model.native
    for path, keys, sha in (
        (model.HERE / "native216.jsonl", native.IDENTITY, native.REFERENCE),
        (model.HERE / "atlas512.jsonl", (*native.IDENTITY, "tier", "split"), native.ATLAS),
        (parallel.INPUTS, native.IDENTITY, native.PARALLEL),
        (validation.INPUTS, independent.IDENTITY, independent.REFERENCE),
    ):
        with path.open("rb") as stream:
            next(stream)
            records = map(model.decode_report, stream)
            if path != validation.INPUTS:
                records = sorted(records, key=lambda r: r["case"])
            yield from _project(records, keys, sha)
    for panel in (size_transfer, mixed_transfer):
        yield from _project(revision.read(panel.ARCHIVE)["rows"], panel.IDENTITY, panel.REFERENCE)
    for panel in (peer, corpus_transfer):
        ref = revision.read(panel.ARCHIVE)["reference"]
        require(model.fingerprint(ref) == panel.REFERENCE, "different earlier Milan receipts")
        # The original acquisition is gce_samples_ns. peer_samples_ns is
        # another boot. Its paced240 originals already appear in expanded.
        yield from (ref["rows"] if panel is peer else ref)


def _check_pair(first, atlas):
    # The full HTTP digest also binds the oracle in early native tables
    # whose projections do not retain a separate expected_stdout digest.
    require(all(first[k] == atlas[k] for k in (*size_transfer.SOLVER, "input_sha256", "request_sha256"))
            and first.get("expected_sha256", atlas["expected_sha256"]) == atlas["expected_sha256"]
            and first.get("reference", "aonohako_wait_rusage") == "aonohako_wait_rusage",
            "different native request or CPU boundary")
    a, b = first["gce_samples_ns"], atlas["gce_samples_ns"]
    reused = first["panel"] == "atlas"
    require(len(a) == len(b) == 7 and all(uint(ns, "native time") > 0 for ns in (*a, *b))
            and (a == b) == reused and atlas["panel"] == ("new" if reused else "legacy"),
            "missing or reused native acquisition")
    return not reused


def matches(rows):
    _project(rows, (*model.native.IDENTITY, "shard", "expected_sha256"), atlas_inputs.REFERENCE)
    prior = {}
    for row in earlier():
        key = row["binary_sha256"], row["input_sha256"]
        if row["panel"] == peer.REPEAT:
            require(prior[key]["panel"] == "expanded" and all(prior[key][k] == row[k]
                    for k in ("request_sha256", "gce_samples_ns")), "different expanded repeat")
            continue
        require(key not in prior, "duplicate earlier native input")
        prior[key] = row
    shared, pairs = [], []
    for row in rows:
        key = row["binary_sha256"], row["input_sha256"]
        if key in prior:
            shared.append(key)
            if _check_pair(prior[key], row):
                pairs.append((prior[key], row))
    medians = sorted([b["request_sha256"], median(a["gce_samples_ns"]), median(b["gce_samples_ns"])]
                     for a, b in pairs)
    require(len(shared) == 1006 and model.fingerprint(sorted(shared)) == INTERSECTION
            and len(pairs) == 494 and model.fingerprint(medians) == MEDIANS, "incomplete Atlas repeat history")
    return pairs


def compare(pairs, estimates):
    earlier_rows, atlas = zip(*pairs)
    result = dict(n=len(pairs), earlier_as_atlas=peer.compare(atlas, [median(r["gce_samples_ns"]) for r in earlier_rows]),
                  earlier=peer.compare(earlier_rows, estimates), atlas=peer.compare(atlas, estimates))
    first = second = 0
    for pct in (20, 30):
        possible = both = 0
        for (old, new), ns in zip(pairs, estimates, strict=True):
            small, large = sorted((median(old["gce_samples_ns"]), median(new["gce_samples_ns"])))
            lower, upper = ((100 - pct) * large + 99) // 100, (100 + pct) * small // 100
            possible += lower <= upper
            both += lower <= ns <= upper
        result[f"within_{pct}pct"] = dict(possible=possible, incompatible=len(pairs) - possible, both=both)
    # One vote per input if any legal integer limit passes every reading
    # in one acquisition and times out every reading in the other.
    for old, new in pairs:
        a, b = old["gce_samples_ns"], new["gce_samples_ns"]
        first += reference_screen.whole_ms_gap(max(a), min(b))
        second += reference_screen.whole_ms_gap(max(b), min(a))
    result["separable_limits"] = dict(n=first + second, earlier_faster=first, atlas_faster=second)
    return result


def score(rows, frozen):
    """Use the same single checked Atlas worker observation against both labels."""
    require(model.fingerprint(frozen) == model.FROZEN_SHA256, "different Atlas model")
    pairs = matches(rows)
    estimates = validation.times([r for _, r in pairs], {"ordinary": frozen})["ordinary"]
    result = {"all": compare(pairs, estimates)}
    # Use the original seven readings on each side, before looking at
    # predictions. An unstable repeat can make median intervals disjoint.
    steady = [(pair, ns) for pair, ns in zip(pairs, estimates, strict=True)
              if all(all(reference_screen.native_gates(r["gce_samples_ns"])[1:]) for r in pair)]
    if steady:
        group, predictions = zip(*steady)
        result["both_native_gates"] = compare(group, predictions)
    for label, trained in (("training", True), ("other", False)):
        subset = [(p, ns) for p, ns in zip(pairs, estimates, strict=True) if (p[0]["panel"] in TRAINING) == trained]
        group, predictions = zip(*subset)
        result[label] = compare(group, predictions)
    return result
