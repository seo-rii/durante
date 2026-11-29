"""Recheck the incremental client and its exact reference using the same registered scorer."""
import argparse
import json
from pathlib import Path
import tarfile

from prepare_state import HERE, PREVIOUS, REFERENCE, REFERENCE_LIBRARY
from replay_cost import replay
from study import encoded

FREEZE = "62ea49bad4e37a3c0702aec9b6864799ca266327"
CANDIDATE = "9bde26cce1b6ed253fa3a5fa45db05a5c8c246d0"
CANDIDATE_LIBRARY = "93f15564fa25e3a555b5cd3894f0c19f564dffc0fd1f31a3e0af2a499d80e984"


def comparison(folder, arm):
    with tarfile.open(folder / "evidence/guest.tar.gz") as src:
        return {(r["graph"], r["solver"], r["mode"], r["rep"]): r["features"]
                for r in map(json.loads, src.extractfile("output/trials.jsonl")) if r["arm"] == arm}


def evaluate(payload=None):
    r = json.loads((HERE / "registration.json").read_bytes())
    hashes = {p["file"]: p["sha256"] for p in r["files"]}
    assert (r["reference_commit"], hashes["client-a/lib/libdurante.so"]) == (REFERENCE, REFERENCE_LIBRARY)
    assert (r["candidate_commit"], hashes["client-b/lib/libdurante.so"]) == (CANDIDATE, CANDIDATE_LIBRARY)
    assert encoded(replay()) == (PREVIOUS / "results.json").read_bytes()
    result = replay(payload, folder=HERE, expected_freeze=FREEZE)
    old = comparison(PREVIOUS, "candidate")
    new = comparison(HERE, "reference")
    assert old.keys() == new.keys() and len(old) == 40
    result["matched_reference_repetitions_across_two_guests"] = sum(old[k] == v for k, v in new.items())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    score = encoded(evaluate(args.payload))
    path = HERE / "results.json"
    if args.write:
        path.write_bytes(score)
    else:
        assert path.read_bytes() == score
    print("Replayed both 104-run guests, 160 terminal/live records, matched source identities and cost criteria.")
