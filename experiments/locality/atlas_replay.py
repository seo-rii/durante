"""One ordinary Aonohako run for each native registration in twelve Atlas shards.

Report the additional executable/input pairs separately. The 1,006 reused
pairs include many training inputs. No label or simulated deadline chooses
a price, a run or a subgroup.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from . import atlas_inputs, atlas_repeats, corpus_transfer, default_model as model, peer, reference_screen
from . import atlas_scaling, revision, transfer, validation, worker_replay
from collect import require


ARCHIVE = model.HERE / "atlas-replay.json.gz"
PRIOR = "04374af1e688b975bf1af3dd9e8e989130d926598a0e93d524e66d3311b943c8"


def previous():
    pairs = corpus_transfer.prior_pairs()
    rows = revision.read(corpus_transfer.ARCHIVE)["reference"]
    transfer.check_reference(corpus_transfer, rows)
    pairs.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(len(pairs) == 1970 and model.fingerprint(sorted(pairs)) == PRIOR, "different prior study")
    return pairs


def partition(rows):
    transfer.check_reference(atlas_inputs, rows)
    prior = previous()
    binaries = {a for a, _ in prior}
    inputs = {b for _, b in prior}
    labels = []
    for row in rows:
        binary, stdin = row["binary_sha256"], row["input_sha256"]
        known = (binary, stdin) in prior
        require(len(row["gce_samples_ns"]) == 7 and binary in binaries and (known or stdin not in inputs),
                "incomplete labels, new solver or reused stdin")
        labels.append("reused" if known else row["panel"])
    require(Counter(labels) == {"reused": 1006, "new": 1024, "legacy": 120}, "wrong Atlas split")
    return labels


def evaluate(rows, prices):
    predictions = validation.times(rows, prices)
    ns = predictions["ordinary"]
    return dict(ordinary=peer.compare(rows, ns), work=peer.compare(rows, predictions["work"]),
                reference_screen=reference_screen.screen(rows, ns),
                hypothetical_10pct_limits=model.integer_limits(rows, ns),
                languages=dict(Counter(r["language"] for r in rows)),
                problems=dict(sorted(Counter(r["problem"] for r in rows).items())),
                binaries=len({r["binary_sha256"] for r in rows}),
                inputs=len({r["input_sha256"] for r in rows}),
                native_at_most_10ms=sum(median(r["gce_samples_ns"]) <= 10_000_000 for r in rows))


def score(data, prices=None):
    require(set(data) == {"reference", "meta", "rows"}, "missing native or worker records")
    worker_replay.check_header(dict(meta=data["meta"], rows=data["rows"]),
                               count=atlas_inputs.COUNT, requests=atlas_inputs.REQUESTS)
    labels = partition(data["reference"])
    if prices is None:
        prices = validation.candidates()
    frozen = prices["ordinary"]
    require(model.fingerprint(frozen) == model.FROZEN_SHA256, "different model")
    groups = {"reused": [], "new": [], "legacy": []}
    checked = worker_replay.checked_receipts(data["reference"], data["rows"], frozen, set())
    for row, label in zip(checked, labels, strict=True):
        groups[label].append(row)
    additional = groups["legacy"] + groups["new"]
    return dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen),
                requests_sha256=atlas_inputs.REQUESTS, host=data["meta"],
                additional=evaluate(additional, prices), repeated_native=atlas_repeats.score(checked, frozen),
                scaling=atlas_scaling.score(checked, frozen, labels),
                by_language={lang: evaluate([r for r in additional if r["language"] == lang], prices)
                             for lang in ("CPP20", "RUST2024")},
                median_at_least_20ms=evaluate([r for r in additional
                                               if median(r["gce_samples_ns"]) >= 20_000_000], prices),
                long=evaluate([r for r in additional if median(r["gce_samples_ns"]) >= 100_000_000], prices),
                **{label: evaluate(rows, prices) for label, rows in groups.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if bool(args.pack) != bool(args.reference):
        parser.error("supply the original native reference and worker replies together")
    if args.pack:
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows, reference=atlas_inputs.read_reference(args.reference))
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2))
