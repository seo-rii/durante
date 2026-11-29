"""Bind the matched clients and transfer cases to their two registered payloads."""
import argparse
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
EARLIER = HERE.parents[1] / "operand_checkpoint_cost"
sys.path.insert(0, str(EARLIER))
from prepare import digest, write_payload
from workload import TRANSFER

CORPUS = "eb5f636be6fcf03137d9cebbe1407b470808b10f03a78d69ca3a5b6bc5d999a0"
BASELINE = "f85b64040fe334b7b0bc73791f5d64b2cabd6e2c"
FINAL = "9bde26cce1b6ed253fa3a5fa45db05a5c8c246d0"
ORIGINAL_LIBRARY = "2331175d7734b3a6b2b6d68fe73274f5bf3f171137c1311f49eb524692064930"
FINAL_LIBRARY = "93f15564fa25e3a555b5cd3894f0c19f564dffc0fd1f31a3e0af2a499d80e984"


def prepare(base, corpus, client, output):
    reg = json.loads((EARLIER / "registration.json").read_bytes())
    assert digest(base.read_bytes()) == reg["archive_sha256"] and digest(corpus.read_bytes()) == CORPUS
    with tarfile.open(base) as archive:
        files = {r["file"]: archive.extractfile(r["file"]).read() for r in reg["files"]}
    assert all(digest(files[r["file"]]) == r["sha256"] for r in reg["files"])
    assert digest(files["client-a/lib/libdurante.so"]) == ORIGINAL_LIBRARY
    files["client-b/lib/libdurante.so"] = client.read_bytes()
    assert digest(files["client-b/lib/libdurante.so"]) == FINAL_LIBRARY
    files["paired.py"] = (HERE / "workload.py").read_bytes()
    plan = json.loads(files["panel.json"])
    with tarfile.open(corpus) as archive:
        public = json.load(archive.extractfile("plan.json"))
        for problem, solver in TRANSFER:
            assert solver in public["solvers"][problem]
            files["bin/" + solver] = archive.extractfile("bin/" + solver).read()
            files["inputs/" + problem] = public["inputs"][problem]["stdin"].encode()
            plan["expected"][problem] = digest(public["inputs"][problem]["expected_stdout"].encode())
    files["panel.json"] = (json.dumps(plan, sort_keys=True, indent=2) + "\n").encode()
    write_payload(files, output)
    return dict(reference_commit=BASELINE, candidate_commit=FINAL, archive_sha256=digest(output.read_bytes()),
                previous_payload_sha256=reg["archive_sha256"], additional_source_sha256=CORPUS,
                expected_stdout_sha256=plan["expected"], files=[dict(file=k, sha256=digest(v)) for k,v in sorted(files.items())])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for opt in ("prior_payload","public_payload","candidate_library","output","registration"):
        cli.add_argument(opt, type=Path)
    args = cli.parse_args()
    reg = prepare(args.prior_payload,args.public_payload,args.candidate_library,args.output)
    args.registration.write_text(json.dumps(reg,sort_keys=True,indent=2)+"\n")
