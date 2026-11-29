"""Build the input-shape payload from the sealed size-study runtime and four original solvers."""
import argparse
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "contest_size_clock"
CHECKPOINT = HERE.parent / "operand_checkpoint_cost"
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_shape_clock.guest import schedule
from experiments.contest_size_clock.prepare import LIBRARY, CLIENT_HASH, digest, encoded, write_payload

BASE = "66c1a4546926c48a45deb06b73f28756786112e8885815e6345c979670119dd3"
MERGE = "f49b1939c00951547c719c45b1fe3439214f8e57"
SOLVERS = {"bin/block8", "bin/radix", "bin/bundles", "bin/residue"}


def manifest(corpus_dir):
    previous = json.loads((PREVIOUS / "registration.json").read_bytes())
    old_files = {row["file"]: row["sha256"] for row in previous["files"]}
    assert previous["archive_sha256"] == BASE and old_files[LIBRARY] == CLIENT_HASH
    inherited = SOLVERS | {LIBRARY, "prior_guest.py", "study.py", "model.py", "reader.py"}
    inherited.update(name for name in old_files if name.startswith("runtime/dynamorio/"))
    hashes = {name: old_files[name] for name in inherited}
    corpus = (corpus_dir / "corpus.json").read_bytes()
    cases = json.loads(corpus)["cases"]
    assert {"bin/" + case["solver"] for case in cases} == SOLVERS
    expected = {}
    supplied = {"guest.py": (CHECKPOINT / "guest.py").read_bytes(),
                "paired.py": (HERE / "guest.py").read_bytes()}
    checkpoint = json.loads((CHECKPOINT / "registration.json").read_bytes())
    checkpoint_guest = next(row for row in checkpoint["files"] if row["file"] == "guest.py")
    assert digest(supplied["guest.py"]) == checkpoint_guest["sha256"]
    for row in cases:
        key = row["case"]
        assert re.fullmatch(r"[-_a-zA-Z0-9]+", key)
        assert re.fullmatch(r"[a-f0-9]{64}", row["stdout_sha256"])
        assert expected.setdefault(key, row["stdout_sha256"]) == row["stdout_sha256"]
        path = "inputs/" + key
        supplied[path] = (corpus_dir / path).read_bytes()
        assert digest(supplied[path]) == row["input_sha256"]
    assert len(expected) == 8 and len(cases) == 16
    plan = {"cases": cases, "expected": expected}
    supplied["panel.json"] = encoded(plan)
    hashes.update({k: digest(v) for k, v in supplied.items()})
    order = schedule(cases)
    reg = dict(previous_payload_sha256=BASE, reference_commit=MERGE, **plan,
               corpus_manifest_sha256=digest(corpus), schedule_sha256=digest(encoded(order)),
               files=[dict(file=k, sha256=v) for k, v in sorted(hashes.items())])
    return reg, inherited, supplied


def prepare(previous_payload, corpus_dir, output):
    assert digest(previous_payload.read_bytes()) == BASE
    reg, inherited, files = manifest(corpus_dir)
    with tarfile.open(previous_payload) as archive:
        for name in inherited:
            files[name] = archive.extractfile(name).read()
    assert {k: digest(v) for k, v in files.items()} == {r["file"]: r["sha256"] for r in reg["files"]}
    write_payload(files, output)
    return dict(reg, archive_sha256=digest(output.read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("previous_payload", "corpus_directory", "output", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    args.registration.write_bytes(encoded(prepare(args.previous_payload, args.corpus_directory, args.output)))
