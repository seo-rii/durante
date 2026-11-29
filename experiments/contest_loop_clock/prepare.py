"""Package the unchanged coin transfer executables with the registered loop-site client."""
import argparse
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_coin_transfer.prepare import CLIENT_HASH, LIBRARY, digest, encoded, write_payload
from experiments.contest_loop_clock.guest import schedule

PRIOR = HERE.parent / "contest_coin_transfer"
PREVIOUS_PAYLOAD = "b6c2712f66f5ae825b77b25dba19718b5cf754d000b0b00ce65ea5bc6b655591"
PROFILE = "profile/libloop_profile.so"
PROFILE_SHA256 = "eeda947593ad9bc219199b4b6f35449fe7372479d950313664976da766b853f3"


def manifest(corpus):
    previous = json.loads((PRIOR / "registration.json").read_bytes())
    assert previous["archive_sha256"] == PREVIOUS_PAYLOAD
    inherited = {r["file"]: r["sha256"] for r in previous["files"] if r["file"].startswith(("runtime/", "bin/"))
                 or r["file"] in (LIBRARY, "prior_guest.py", "study.py", "reader.py", "model.py")}
    assert inherited[LIBRARY] == CLIENT_HASH
    data = (corpus / "corpus.json").read_bytes()
    cases = json.loads(data)["cases"]
    assert len(cases) == len({(c["case"],c["solver"]) for c in cases}) == 44
    assert all(str(c["problem"]) == "3610093" and c["solver"] in ("bundles","residue","frontier") for c in cases)
    expected = {}
    inputs = {"guest.py": (HERE / "guest.py").read_bytes()}
    for c in cases:
        name = c["case"]
        assert re.fullmatch("[-a-z0-9]+", name) and re.fullmatch("[0-9a-f]{64}", c["stdout_sha256"])
        assert expected.setdefault(name,c["stdout_sha256"]) == c["stdout_sha256"]
        path = "inputs/" + name
        inputs[path] = (corpus/path).read_bytes()
        assert digest(inputs[path]) == c["input_sha256"]
    assert len(expected) == 17
    plan = dict(cases=cases, expected=expected)
    inputs["panel.json"] = encoded(plan)
    hashes = {**inherited, PROFILE: PROFILE_SHA256, **{k:digest(v) for k,v in inputs.items()}}
    reg = dict(previous_payload_sha256=PREVIOUS_PAYLOAD, reference_commit=previous["reference_commit"],
               profile_source_sha256=digest((HERE/"client.c").read_bytes()), corpus_manifest_sha256=digest(data),
               schedule_sha256=digest(encoded(schedule(cases))), **plan,
               files=[dict(file=k,sha256=v) for k,v in sorted(hashes.items())])
    return reg, inherited, inputs


def prepare(previous_payload, client, corpus, output):
    assert digest(previous_payload.read_bytes()) == PREVIOUS_PAYLOAD
    reg, inherited, contents = manifest(corpus)
    with tarfile.open(previous_payload) as archive:
        for k,v in inherited.items():
            contents[k] = archive.extractfile(k).read()
            assert digest(contents[k]) == v
    contents[PROFILE] = client.read_bytes()
    assert digest(contents[PROFILE]) == PROFILE_SHA256
    write_payload(contents, output)
    return dict(reg, archive_sha256=digest(output.read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("previous_payload", "client", "corpus", "output", "registration"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    args.registration.write_bytes(encoded(prepare(args.previous_payload, args.client, args.corpus, args.output)))
