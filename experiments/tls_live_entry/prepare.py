#!/usr/bin/env python3
"""Export the 80 native confirmation cases and build their ten solvers.

The sources, inputs and oracles are the registered expanded confirmation
panel (experiments/contest_confirmation/expanded-manifest.json). The solvers
use Aonohako's ordinary compile flags: static C++20 and the default Rust
toolchain link. The destination must not exist.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parent
sys.path.insert(0, str(EXPERIMENTS))
from contest_long_native.corpus import ROOT  # noqa: E402

COMMANDS = {
    "CPP20": ["g++", "-O2", "-Wall", "-lm", "--static", "-pipe", "-DONLINE_JUDGE=1", "-std=gnu++20"],
    "RUST2024": ["rustc", "--edition", "2024", "-O", "--cfg", "ONLINE_JUDGE"],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    args.destination.mkdir()
    corpus = args.destination / "corpus"
    subprocess.run([sys.executable, "-B", str(EXPERIMENTS / "contest_confirmation/expanded.py"),
                    "--export", str(corpus)], check=True)
    manifest = json.loads((corpus / "manifest.json").read_bytes())["cases"]
    binaries = args.destination / "bin"
    binaries.mkdir()
    cases = []
    built = {}
    for case in manifest:
        language = case["language"]
        if language not in COMMANDS:
            continue
        source = case["source"]
        if source not in built:
            target = binaries / source.replace("/", "_").rsplit(".", 1)[0]
            subprocess.run([*COMMANDS[language], str(ROOT / source), "-o", str(target)], check=True)
            built[source] = target.name
        cases.append({"case": case["case_id"], "language": language, "binary": built[source]})
    (args.destination / "cases.json").write_text(json.dumps(cases, indent=1) + "\n")
    print(f"cases={len(cases)} binaries={len(built)}")


if __name__ == "__main__":
    main()
