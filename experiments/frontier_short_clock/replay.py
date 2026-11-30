"""Check registered native CPU and both complete loop counts for every trial on both boots."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_loop_clock.replay import histogram_row
from experiments.contest_shape_clock.replay import verify_boots
from experiments.frontier_short_clock.corpus import export
from experiments.frontier_short_clock.guest import schedule
from experiments.frontier_short_clock.prepare import encoded, manifest, prepare
from experiments.frontier_short_clock.score import score

FREEZE = "ffe7117907041037b69126ded2d9f5e2d4c2a7b8"


def replay(payload=None, registered_files=None):
    reg = json.loads((HERE / "registration.json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        export(folder)
        expected, _, _ = manifest(folder)
        assert expected == {k:v for k,v in reg.items() if k != "archive_sha256"}
        if registered_files is not None:
            assert prepare(registered_files, folder, folder / "rebuilt.tar.gz") == reg
    return verify_boots(HERE, FREEZE, reg, schedule(reg["cases"]), payload, score,
                        expected_trials=176, extra_readers={"histogram": histogram_row})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--registered-files", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = encoded(replay(args.payload, args.registered_files))
    path = HERE / "results.json"
    if args.write:
        path.write_bytes(result)
    else:
        assert path.read_bytes() == result
    print("Verified 288 native launches and 64 full branch histograms on two CPU-1 boots.")
