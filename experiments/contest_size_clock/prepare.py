"""Package the nine oracle-checked inputs with six #160 static solvers and its final client."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIRECT = HERE.parent / "operand_state_cost/direct"
sys.path.insert(0, str(ROOT))
from experiments.operand_checkpoint_cost.prepare import write_payload

from experiments.contest_size_clock.guest import schedule

BASE = "031378b7e5883deccba6a7c209fcd18fd0504f7089b234b4c388677a92b17d61"
MERGE = "c5b5b49b94e715836c426f5a0dbe7d2540ab1dda"
LIBRARY = "client-b/lib/libdurante.so"
CLIENT_HASH = "93f15564fa25e3a555b5cd3894f0c19f564dffc0fd1f31a3e0af2a499d80e984"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def inherited_hashes(cases):
    prior = json.loads((DIRECT / "registration.json").read_bytes())
    assert prior["archive_sha256"] == BASE
    files = {r["file"]: r["sha256"] for r in prior["files"]}
    assert files[LIBRARY] == CLIENT_HASH
    solvers = {"bin/" + c["solver"] for c in cases}
    assert len(solvers) == 6
    used = solvers | {LIBRARY, "reader.py", "prior_guest.py", "study.py", "model.py"}
    used.update(k for k in files if k.startswith("runtime/dynamorio/"))
    return {k: files[k] for k in used}


def panel(corpus):
    rows = corpus["cases"]
    order = schedule(rows)
    assert len(set(order)) == len(order) == 144
    expected = {}
    input_hashes = {}
    for row in rows:
        case = row["case"]
        assert re.fullmatch(r"[a-zA-Z0-9_-]+", case)
        assert re.fullmatch(r"[0-9a-f]{64}", row["stdout_sha256"])
        assert re.fullmatch(r"[0-9a-f]{64}", row["input_sha256"])
        assert expected.setdefault(case, row["stdout_sha256"]) == row["stdout_sha256"]
        assert input_hashes.setdefault(case, row["input_sha256"]) == row["input_sha256"]
    assert len(expected) == 9
    return {"cases": rows, "expected": expected}, input_hashes


def prepare(base, corpus_dir, output):
    assert digest(base.read_bytes()) == BASE
    corpus_bytes = (corpus_dir / "corpus.json").read_bytes()
    plan, positions = panel(json.loads(corpus_bytes))
    inherited = inherited_hashes(plan["cases"])
    with tarfile.open(base) as archive:
        files = {k: archive.extractfile(k).read() for k in inherited}
    assert {k: digest(v) for k, v in files.items()} == inherited
    for case, expected in positions.items():
        key = "inputs/" + case
        files[key] = (corpus_dir / key).read_bytes()
        assert digest(files[key]) == expected
    files["panel.json"] = encoded(plan)
    files["guest.py"] = (HERE / "guest.py").read_bytes()
    write_payload(files, output)
    return dict(archive_sha256=digest(output.read_bytes()), previous_payload_sha256=BASE,
                reference_commit=MERGE, corpus_manifest_sha256=digest(corpus_bytes),
                schedule_sha256=digest(encoded(schedule(plan["cases"]))), **plan,
                files=[dict(file=k, sha256=digest(v)) for k, v in sorted(files.items())])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("previous_payload", "corpus_directory", "output", "registration"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    reg = prepare(args.previous_payload, args.corpus_directory, args.output)
    args.registration.write_bytes(encoded(reg))
