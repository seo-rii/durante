"""Check the oracle inputs, full counter records and private-boot receipts for the shape panel."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_shape_clock.guest import schedule
from experiments.contest_shape_clock.prepare import encoded, manifest, prepare
from experiments.contest_shape_clock.score import score

sys.path.insert(0, str(HERE.parent / "operand_checkpoint_cost"))
from replay_cost import qualified_rows

# Both boots are declared in one registration. Record its commit after publication.
FREEZE = "e5ae1062badd83bfa0ff33d03a478a3b0916cd55"


def replay(payload=None, previous_payload=None):
    reg = json.loads((HERE / "registration.json").read_bytes())
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        corpus = root / "corpus"
        subprocess.run([sys.executable, "-B", HERE / "corpus.py", corpus], check=True)
        expected, _, _ = manifest(corpus)
        assert expected == {k: v for k, v in reg.items() if k != "archive_sha256"}
        if previous_payload is not None:
            assert prepare(previous_payload, corpus, root / "rebuilt.tar.gz") == reg
    return verify_boots(HERE, FREEZE, reg, schedule(reg["cases"]), payload, score)


def verify_boots(folder, freeze, registration, order, payload, score_rows, *, expected_trials=None, extra_readers=None):
    """Check two CPU1 guest receipts and score their complete ordered journals."""
    if expected_trials is None:
        expected_trials = 8 * len(registration["cases"])
    assert len(order) == len(set(order)) == expected_trials
    observations = {}
    boot_ids, names = set(), set()
    for phase in ("primary", "repeat"):
        evidence = folder / "evidence" / phase
        cloud = json.loads((evidence / "cloud.json").read_bytes())
        assert cloud["attempt"]["phase"] == phase
        uploads = cloud["independent_downloads"]
        assert uploads["first_sha256"] == uploads["second_sha256"] == uploads["remote_sha256"] == cloud["raw"]["remote_sha256"]
        assert cloud["platform"]["zone"] == "asia-northeast3-a" and cloud["platform"]["image_id"] == "2250282185721494505"
        boot_ids.add(cloud["raw"]["boot_sha256"])
        names.add(cloud["independent_cleanup"]["name"])
        rows = qualified_rows(folder, freeze, order, registration["expected"], payload, evidence_dir=evidence,
                              extra_readers=extra_readers)
        observations[phase] = score_rows(rows, registration["cases"])
    assert len(boot_ids) == len(names) == 2
    return observations


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--previous-payload", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = encoded(replay(args.payload, args.previous_payload))
    path = HERE / "results.json"
    if args.write:
        path.write_bytes(result)
    else:
        assert result == path.read_bytes()
    print("Replayed both CPU1 shape-panel boots, all native trials and combined terminal/live records.")
