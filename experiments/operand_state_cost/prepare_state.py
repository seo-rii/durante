"""Build the registered second pair using the earlier 104-run benchmark."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "operand_checkpoint_cost"
sys.path.insert(0, str(PREVIOUS))
from prepare import digest, prepare

REFERENCE = "15fe5e3a1db499294589bca35f269115767bd7e1"
REFERENCE_LIBRARY = "bab8075b9068028093af3cf208ca8073f26cb0f18e401b7325dab91d108bcbb7"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "reference_client", "candidate_client", "candidate_commit", "output", "registration"):
        parser.add_argument(arg)
    args = parser.parse_args()
    reference = Path(args.reference_client)
    assert digest(reference.read_bytes()) == REFERENCE_LIBRARY
    assert re.fullmatch("[a-f0-9]{40}", args.candidate_commit)
    reg = prepare(Path(args.base), reference, Path(args.candidate_client), args.candidate_commit, Path(args.output))
    reg["reference_commit"] = REFERENCE
    Path(args.registration).write_text(json.dumps(reg, sort_keys=True, indent=2) + "\n")
