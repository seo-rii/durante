"""Generate the frozen confirmation inputs and check their solvers without collecting timings."""

import argparse
from itertools import chain
from pathlib import Path
import subprocess
import sys
import tempfile

import native
from contest_hundred.verify import build
from contest_long_native.corpus import ROOT, export_cases


HERE = Path(__file__).resolve().parent


def cases():
    from managed import cases as managed_cases

    return chain(native.cases(), managed_cases())


def verified(rows, work):
    commands = {}
    for row in rows:
        name, _, _, language, source, data, answer = row
        if source not in commands:
            directory = work / str(len(commands))
            directory.mkdir()
            commands[source] = build(language, ROOT / source, directory)
        result = subprocess.run(commands[source], input=data, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, cwd=work, check=False)
        if result.returncode or result.stdout != answer:
            raise ValueError(f"{name}: solver exit {result.returncode}, "
                             f"output match {result.stdout == answer}, stderr {result.stderr[-512:]!r}")
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="write inputs and oracles to a new directory")
    parser.add_argument("--verify", action="store_true", help="build and check each source against its exact oracle")
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        rows = cases()
        if args.verify:
            rows = verified(rows, Path(tmp))
        manifest = export_cases(args.export, rows)
    if args.verify or args.export:
        if manifest != (HERE / "manifest.json").read_bytes():
            raise ValueError("generated inputs, oracles or sources differ from the frozen registration")
    if args.export:
        (args.export / "manifest.json").write_bytes(manifest)
    else:
        sys.stdout.buffer.write(manifest)


if __name__ == "__main__":
    main()
