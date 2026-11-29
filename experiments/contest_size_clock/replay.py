"""Replay registered inputs, count records, CPU receipts and the frozen size forecasts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_size_clock.guest import schedule
from experiments.contest_size_clock.prepare import BASE, MERGE, digest, encoded, inherited_hashes, panel, prepare
from experiments.contest_size_clock.score import score

# Use the same per-PID/terminal/live decoder and CPU receipt checks as #160.
sys.path.insert(0, str(HERE.parent / "operand_checkpoint_cost"))
from replay_cost import qualified_rows

# Filled after publication of the registration, before collection of any outcomes.
FREEZE = ""


def replay(payload=None, previous_payload=None):
    reg = json.loads((HERE / "registration.json").read_bytes())
    assert reg["previous_payload_sha256"] == BASE and reg["reference_commit"] == MERGE
    with tempfile.TemporaryDirectory() as scratch:
        corpus = Path(scratch) / "corpus"
        subprocess.run([sys.executable, "-B", HERE / "corpus.py", corpus], check=True)
        manifest = (corpus / "corpus.json").read_bytes()
        assert digest(manifest) == reg["corpus_manifest_sha256"]
        plan, input_hashes = panel(json.loads(manifest))
        assert plan == {"cases": reg["cases"], "expected": reg["expected"]}
        files = inherited_hashes(plan["cases"])
        for case, expected in input_hashes.items():
            key = "inputs/" + case
            files[key] = digest((corpus / key).read_bytes())
            assert files[key] == expected
        files["guest.py"] = digest((HERE / "guest.py").read_bytes())
        files["panel.json"] = digest(encoded(plan))
        assert files == {r["file"]: r["sha256"] for r in reg["files"]}
        if previous_payload is not None:
            assert prepare(previous_payload, corpus, Path(scratch) / "rebuilt.tar.gz") == reg

    order = schedule(plan["cases"])
    assert len(order) == 144 and len(set(order)) == 144
    assert digest(encoded(order)) == reg["schedule_sha256"]
    receipts = json.loads((HERE / "evidence/cloud.json").read_bytes())
    uploads = receipts["independent_downloads"]
    assert uploads["first_sha256"] == uploads["second_sha256"] == uploads["remote_sha256"] == receipts["raw"]["remote_sha256"]
    assert receipts["platform"]["zone"] == "asia-northeast3-a"
    assert receipts["platform"]["image_id"] == "2250282185721494505"
    rows = qualified_rows(HERE, FREEZE, order, plan["expected"], payload)
    return score(rows, plan["cases"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--previous-payload", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = encoded(replay(args.payload, args.previous_payload))
    output = HERE / "results.json"
    if args.write:
        output.write_bytes(result)
    else:
        assert output.read_bytes() == result
    print("Verified 90 whole-launch native trials and 54 combined terminal/live reports across 18 cells.")
