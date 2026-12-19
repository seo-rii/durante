"""Replay the first Atlas worker capture, before examining the 1,144 fresh pairs.

Rebuild with reconstruct(snapshot) where snapshot contains src/, src.sha
and data/{atlas-replay.json.gz,atlas-replay-scores.json}. Only that pinned
Python snapshot handles the historical installation's full reports.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys


ARCHIVE = Path(__file__).with_name("before-atlas-replay.json.gz")
SOURCES = "eaa3a7ec300ecca37cb9ead56e0f1a815ba43752c18de50419cacdd19cd8b8f8"
ORIGINAL = "195efe2342b3bfd85cfab833a29cbe53f81425f2385f88d7ea2b68d7e59cf139"
COMPRESSED = "a6248db71179eefed651e6c5fa311f717fbdc0bd48b64bba9447740f771b3814"
SCORES = "6252335d415abe58c176e18f493521ee74af36dbe5ddaa678c9e55f0513a3579"
PAYLOAD = "4264edcc2e7147a5ea401e81db63bd2d247ce50a67ba00718107bfa51f3c1792"


def _original():
    """In an isolated interpreter with the original checkout as the only project import root."""
    if sha256(Path("../src.sha").read_bytes()).hexdigest() != SOURCES:
        raise ValueError("changed Atlas source manifest")
    subprocess.run(["sha256sum", "--check", "--quiet", "../src.sha"], check=True)
    sys.path.insert(0, str(Path.cwd()))
    from experiments.locality import atlas_inputs, atlas_replay, default_model as model, revision, validation, worker_replay
    from collect import require

    path = Path("../data/atlas-replay.json.gz")
    require(sha256(path.read_bytes()).hexdigest() == COMPRESSED, "changed original Atlas archive")
    data = revision.read(path)
    require(model.fingerprint(data) == ORIGINAL, "changed original Atlas responses")
    prices = validation.candidates()
    published = model.decode_report(path.with_name("atlas-replay-scores.json").read_bytes())
    require(model.fingerprint(published) == SCORES == model.fingerprint(atlas_replay.score(data, prices)),
            "original Atlas score did not reproduce")

    reference = data["reference"]
    labels = atlas_replay.partition(reference)
    measured = []
    for spec, reply in zip(reference, data["rows"], strict=True):
        work = worker_replay.checked_work(spec, reply, prices["ordinary"])
        measured.append(revision.compact(spec, work, source=model.NEW_SOURCE))
    meta = dict(source=model.NEW_SOURCE, client=model.NEW_CLIENT, host=data["meta"],
                source_manifest_sha256=SOURCES, raw_sha256=ORIGINAL, gzip_sha256=COMPRESSED,
                scores_sha256=SCORES, model_sha256=model.FROZEN_SHA256, prices_sha256=model.fingerprint(prices),
                reference_sha256=atlas_inputs.REFERENCE, requests_sha256=atlas_inputs.REQUESTS)
    return dict(meta=meta, labels=labels, measured=measured)


def reconstruct(snapshot):
    """Return the compact payload without writing into the original checkout."""
    from . import default_model as model
    raw = subprocess.check_output([sys.executable, "-I", "-B", Path(__file__).resolve(), "--original"],
                                  cwd=Path(snapshot) / "src")
    data = model.decode_report(raw)
    if model.fingerprint(data) != PAYLOAD:
        raise ValueError("changed first Atlas compact projection")
    return data


def attach(data, reference):
    from . import atlas_inputs, atlas_repeats, default_model as model, revision, transfer
    from collect import require

    require(model.fingerprint(data) == PAYLOAD and model.fingerprint(reference) == atlas_inputs.REFERENCE,
            "different first Atlas capture or native reference")
    meta = data["meta"]
    require(meta["source"] == transfer.BEFORE_SPACING and meta["client"] == transfer.BEFORE_SPACING_CLIENT
            and meta["model_sha256"] == model.FROZEN_SHA256 and meta["reference_sha256"] == atlas_inputs.REFERENCE
            and meta["requests_sha256"] == atlas_inputs.REQUESTS and meta["source_manifest_sha256"] == SOURCES
            and meta["raw_sha256"] == ORIGINAL and meta["gzip_sha256"] == COMPRESSED and meta["scores_sha256"] == SCORES,
            "different historical Atlas identity")
    labels = data["labels"]
    reused = sorted((r["binary_sha256"], r["input_sha256"])
                    for r, label in zip(reference, labels, strict=True) if label == "reused")
    require(Counter(labels) == {"legacy": 120, "new": 1024, "reused": 1006}
            and model.fingerprint(reused) == atlas_repeats.INTERSECTION, "changed first Atlas split")
    return revision.attach(reference, data["measured"], source=transfer.BEFORE_SPACING)


def score(reference, prices):
    from . import atlas_replay, default_model as model, revision
    from collect import require

    data = revision.read(ARCHIVE)
    rows = attach(data, reference)
    require(model.fingerprint(prices["ordinary"]) == model.FROZEN_SHA256
            and model.fingerprint(prices) == data["meta"]["prices_sha256"], "different first Atlas prices")
    additional = [r for r, label in zip(rows, data["labels"], strict=True) if label != "reused"]
    return dict(meta=data["meta"], additional=atlas_replay.evaluate(additional, prices),
                median_at_least_20ms=atlas_replay.evaluate(
                    [r for r in additional if median(r["gce_samples_ns"]) >= 20_000_000], prices),
                long=atlas_replay.evaluate([r for r in additional if median(r["gce_samples_ns"]) >= 100_000_000], prices))


if __name__ == "__main__" and sys.argv[1:] == ["--original"]:
    print(json.dumps(_original(), separators=(",", ":"), allow_nan=False))
