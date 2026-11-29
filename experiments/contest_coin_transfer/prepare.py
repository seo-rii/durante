"""Package the registered shape-study runtime with three identical Aonohako #230 solvers."""
import argparse
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SHAPES = HERE.parent / "contest_shape_clock"
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_coin_transfer.guest import schedule
from experiments.contest_shape_clock.prepare import LIBRARY, CLIENT_HASH, digest, encoded, write_payload

SHAPE_PAYLOAD = "e188dd83d4a8e22bc4e4fe5e46d69575f3b3f99d1c37a2a01a763eb21e41271d"
AONO_COMMIT = "3d9c9a4d41841df58b2557fc902bc61f79480817"
AONO_PAYLOAD = "e27de17d0345a08e26202f5a284edd8b01cb2b47efb017a1d88bf85c89d2224d"
AONO_REGISTRATION = "8f7d3364a2fe50cf31d8545247d0b0a803ff02c74ce2205a78759b5e20a2b3dc"
FRONTIER = "bin/frontier"
FRONTIER_SHA256 = "24db172a314ab5eca56f2a5251cd44314ec805fd4f51b170fe7d9f0a48753ede"
SOLVERS = {"bundles", "residue", "frontier"}


def manifest(corpus_dir):
    shapes = json.loads((SHAPES / "registration.json").read_bytes())
    assert shapes["archive_sha256"] == SHAPE_PAYLOAD
    shape_files = {r["file"]: r["sha256"] for r in shapes["files"]}
    assert shape_files[LIBRARY] == CLIENT_HASH
    inherited = {k: v for k, v in shape_files.items()
                 if k.startswith("runtime/") or k in {LIBRARY, "guest.py", "prior_guest.py", "reader.py", "study.py",
                                                       "model.py", "bin/bundles", "bin/residue"}}
    corpus = (corpus_dir / "corpus.json").read_bytes()
    cases = json.loads(corpus)["cases"]
    expected = {}
    inputs = {"paired.py": (HERE / "guest.py").read_bytes()}
    for c in cases:
        key, solver = c["case"], c["solver"]
        assert re.fullmatch(r"[-a-z0-9]+", key) and solver in SOLVERS and str(c["problem"]) == "3610093"
        assert re.fullmatch(r"[a-f0-9]{64}", c["stdout_sha256"])
        assert expected.setdefault(key, c["stdout_sha256"]) == c["stdout_sha256"]
        path = "inputs/" + key
        inputs[path] = (corpus_dir / path).read_bytes()
        assert digest(inputs[path]) == c["input_sha256"]
    assert len(expected) == 4 and {(r["case"], r["solver"]) for r in cases} == {(k,s) for k in expected for s in SOLVERS}
    plan = {"cases": cases, "expected": expected}
    inputs["panel.json"] = encoded(plan)
    hashes = {**inherited, FRONTIER: FRONTIER_SHA256, **{k: digest(v) for k, v in inputs.items()}}
    registry = dict(previous_payload_sha256=SHAPE_PAYLOAD, aonohako_commit=AONO_COMMIT, aonohako_payload_sha256=AONO_PAYLOAD,
                    aonohako_registration_sha256=AONO_REGISTRATION, reference_commit=shapes["reference_commit"],
                    corpus_manifest_sha256=digest(corpus), schedule_sha256=digest(encoded(schedule(cases))), **plan,
                    files=[dict(file=k,sha256=v) for k,v in sorted(hashes.items())])
    return registry, inherited, inputs


def prepare(previous_payload, aonohako_payload, corpus_dir, target):
    assert digest(previous_payload.read_bytes()) == SHAPE_PAYLOAD and digest(aonohako_payload.read_bytes()) == AONO_PAYLOAD
    reg, inherited, files = manifest(corpus_dir)
    with tarfile.open(previous_payload) as shape:
        for path, expected in inherited.items():
            files[path] = shape.extractfile(path).read()
            assert digest(files[path]) == expected
    with tarfile.open(aonohako_payload) as source:
        for s in sorted(SOLVERS):
            path = "bin/" + s
            data = source.extractfile(path).read()
            if path == FRONTIER:
                assert digest(data) == FRONTIER_SHA256
                files[path] = data
            else:
                assert data == files[path]
    assert {k: digest(v) for k, v in files.items()} == {r["file"]: r["sha256"] for r in reg["files"]}
    write_payload(files, target)
    return dict(reg, archive_sha256=digest(target.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("shape_payload", "aonohako_payload", "corpus_directory", "output", "registration"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.registration.write_bytes(encoded(prepare(args.shape_payload, args.aonohako_payload, args.corpus_directory, args.output)))
