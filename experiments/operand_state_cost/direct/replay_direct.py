"""Read the registered original/final paired counters and direct CPU totals."""
import argparse
import json
from pathlib import Path
import tarfile

from prepare_direct import BASELINE, CORPUS, EARLIER, FINAL, FINAL_LIBRARY, HERE, ORIGINAL_LIBRARY, digest
from replay_cost import previous, qualified_rows
from study import encoded
from workload import TRANSFER, schedule, score

FREEZE = "8e7b82aac27f5a46e9e0b9dbe0b871bfc2033274"


def replay(payload=None, public_payload=None):
    reg = json.loads((HERE / "registration.json").read_bytes())
    prior = json.loads((EARLIER / "registration.json").read_bytes())
    assert reg["previous_payload_sha256"] == prior["archive_sha256"] and reg["additional_source_sha256"] == CORPUS
    assert (reg["reference_commit"], reg["candidate_commit"]) == (BASELINE, FINAL)
    files = {r["file"]:r["sha256"] for r in reg["files"]}
    old = {r["file"]:r["sha256"] for r in prior["files"]}
    added = {"inputs/"+k for k, _ in TRANSFER} | {"bin/"+s for _, s in TRANSFER}
    assert set(files) == set(old) | added
    assert {key for key in old if old[key] != files[key]} == {"paired.py", "panel.json", "client-b/lib/libdurante.so"}
    assert files["client-a/lib/libdurante.so"] == ORIGINAL_LIBRARY and files["client-b/lib/libdurante.so"] == FINAL_LIBRARY
    assert files["paired.py"] == digest((HERE / "workload.py").read_bytes())
    golden = reg["expected_stdout_sha256"]
    previous_golden, _ = previous()
    assert golden == {**previous_golden, **{k: golden[k] for k, _ in TRANSFER}}
    if public_payload is not None:
        assert digest(public_payload.read_bytes()) == CORPUS
        with tarfile.open(public_payload) as source:
            plan = json.load(source.extractfile("plan.json"))
            for k, s in TRANSFER:
                assert s in plan["solvers"][k]
                assert digest(source.extractfile("bin/" + s).read()) == files["bin/" + s]
                assert digest(plan["inputs"][k]["stdin"].encode()) == files["inputs/" + k]
                assert digest(plan["inputs"][k]["expected_stdout"].encode()) == golden[k]
    if payload is not None:
        with tarfile.open(payload) as source:
            assert json.load(source.extractfile("panel.json"))["expected"] == golden
    order = schedule()
    assert len(order) == len(set(order)) == 144
    return score(qualified_rows(HERE, FREEZE, order, golden, payload))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--payload", type=Path)
    p.add_argument("--public-payload", type=Path)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    result = encoded(replay(args.payload, args.public_payload))
    path = HERE / "results.json"
    if args.write:
        path.write_bytes(result)
    else:
        assert path.read_bytes() == result
    print("Verified 144 original/final/native trials, including 96 terminal and live reports in 48 matched pairs.")
