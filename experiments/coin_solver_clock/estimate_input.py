"""Diagnose native CPU for a registered minimum-coin ELF and ordinary input on Linux x86-64."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.coin_solver_clock.model import load_model, predict
from experiments.contest_loop_clock.guest import parse_histogram
from experiments.frontier_locality_clock.input_profile import copy_checked, profile_input


def measure(model, executable, registered_files, input_stream):
    if not __debug__:
        raise ValueError("enable Python assertions to validate the registered histogram")
    with executable.open("rb") as src:
        elf = file_digest(src, "sha256").hexdigest()
    if elf not in model["solvers"]:
        return predict(model, elf, {}), None, None
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        # The shared runner has one private executable pathname. Each registered
        # program reads its problem from stdin and takes no argv-dependent options.
        copy_checked(executable, root / "bin/frontier", elf, "submitted executable")
        for name, digest in model["runtime_files"].items():
            copy_checked(registered_files / name, root / name, digest, name)
        ins, outs, sites = profile_input(root, input_stream, root / "profile/libloop_profile.so", parse_histogram)
    return predict(model, elf, sites), ins, outs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True, type=Path, metavar="ELF")
    parser.add_argument("--registered-files", required=True, type=Path, metavar="DIR",
                        help="directory with runtime/dynamorio and profile/libloop_profile.so")
    parser.add_argument("--stdin", required=True, type=argparse.FileType("rb"), metavar="FILE", help="input file, or - for stdin")
    args = parser.parse_args()
    try:
        result, ins, outs = measure(load_model(), args.executable, args.registered_files, args.stdin)
        print(json.dumps(dict(result, stdin_sha256=ins, stdout_sha256=outs), sort_keys=True, allow_nan=False))
    except (ValueError, OSError, AssertionError) as exc:
        parser.exit(2, f"cannot estimate input: {exc or 'invalid measurement evidence'}\n")
