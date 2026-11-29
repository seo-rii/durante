#!/usr/bin/env python3
"""Compare the counts of deterministic contest cells across configurations.

  python3 -B experiments/java_timing/parity.py --output evidence/count-parity.json \
      --runner-bin target/release/durante \
      --config main=SDK_MAIN,CLIENT_MAIN --config both=SDK,CLIENT [...]

Runs tests/contest_corpus.py with --no-aslr for the natively compiled,
single-threaded languages (static and dynamic C++, Rust) once per configuration
(an SDK and a client), and records each cell's instruction and REP counts by
mode. Each configuration is first copied to the same path: the runtime passes
its own and the client's paths to the program in its environment, and a
different length changes what the C library's start-up executes. The corpus
output, and so each program's path, is the same directory for the same reason. Counts of these cells are exact, so a runtime or client change that does
not change what is counted gives identical counts. Every configuration must
agree with the first on every (problem, language, mode) whose measurement is
complete; budget-half runs stop at their budget and are compared by state only.
Rust's start-up parses /proc/self/maps (glibc's pthread_getattr_np), which
lists the runtime's and the client's mappings, so its counts follow where they
are mapped: its differences are reported separately and do not fail the check.
"""
import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "contest"))
from contest_corpus import LANGS as CORPUS_LANGS, MODES, problems  # noqa: E402
from verify_counts import COUNTERS, require, validate_cells  # noqa: E402

LANGS = ("cpp-static", "cpp-dyn", "rust")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(config, sdk, client, args, work):
    out = work / "run"  # The same path for every configuration, as are the programs' paths.
    shutil.rmtree(out, ignore_errors=True)
    stage = work / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    shutil.copytree(sdk, stage / "sdk", symlinks=True)
    shutil.copy2(client, stage / "libdurante.so")
    subprocess.run([sys.executable, str(ROOT / "tests/contest_corpus.py"), "--sdk", str(stage / "sdk"),
                    "--client", str(stage / "libdurante.so"), "--runner-bin", str(args.runner_bin),
                    "--output-dir", str(out),
                    "--no-aslr", "--repeat", "1", *[a for lang in LANGS for a in ("--lang", lang)]],
                   check=True, capture_output=True)
    results = json.loads((out / "results.json").read_text())
    return counts_by_cell(results)


def counts_by_cell(results):
    require(results["schema"] == 1 and results["build_failures"] == [] and
            results["settings"]["repeat"] == 1 and results["settings"]["no_aslr"] is True,
            "incomplete corpus build or unexpected execution settings")
    cells = {}
    native = set()
    for row in results["rows"]:
        key = f'{row["problem"]}/{row["lang"]}/{row["mode"]}'
        if row["mode"] == "native":
            require(key not in native and row["errors"] == [] and row["exit"] == 0 and
                    row["output_ok"] is True, f"duplicate or failed native control: {key}")
            native.add(key)
            continue
        require(key not in cells, f"duplicate measured contest cell: {key}")
        m = (row.get("report") or {}).get("measurement", {})
        cells[key] = {"errors": row["errors"], **{k: m.get(k) for k in ("valid", "complete", *COUNTERS)}}
    expected_native = {f"{p}/{lang}/native" for p in problems.PROBLEMS for lang in LANGS}
    require(native == expected_native, "missing or extra native controls")
    return cells


def compare(cells):
    require(len(cells) >= 2, "count parity needs at least two configurations")
    expected = {"/".join(parts) for parts in product(problems.PROBLEMS, LANGS, MODES)
                if parts[2] != "native"}
    for name, rows in cells.items():
        validate_cells(name, rows, expected)

    baseline, *others = cells
    differences, maps_dependent, compared = [], [], 0
    for key, base in cells[baseline].items():
        _, lang, mode = key.split("/")
        if mode == "budget-half":
            continue
        for name in others:
            other = cells[name][key]
            compared += 1
            if any(other[k] != base[k] for k in COUNTERS):
                target = maps_dependent if CORPUS_LANGS[lang].reads_maps else differences
                target.append({"cell": key, "config": name, "base": base, "other": other})
    return compared, differences, maps_dependent


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runner-bin", type=Path, required=True)
    parser.add_argument("--config", action="append", required=True, help="NAME=SDK,CLIENT")
    args = parser.parse_args()
    args.runner_bin = args.runner_bin.resolve()
    configs = {}
    for spec in args.config:
        name, sep, paths = spec.partition("=")
        files = paths.split(",")
        if not sep or not name or len(files) != 2 or not all(files):
            parser.error("expected NAME=SDK,CLIENT")
        if name in configs:
            parser.error(f"repeated configuration: {name}")
        configs[name] = tuple(Path(p).resolve() for p in files)
    if len(configs) < 2:
        parser.error("count parity needs at least two configurations")
    provenance = {name: {"libdynamorio_release_sha256": sha256(sdk / "lib64/release/libdynamorio.so"),
                         "client_sha256": sha256(client)} for name, (sdk, client) in configs.items()}
    with tempfile.TemporaryDirectory(prefix="count-parity-", dir=args.output.resolve().parent) as tmp:
        cells = {name: run(name, sdk, client, args, Path(tmp)) for name, (sdk, client) in configs.items()}
    compared, differences, maps_dependent = compare(cells)
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
    result = {"schema": 1, "command": sys.argv, "git_head": git.stdout.strip(), "langs": list(LANGS),
              "configs": provenance, "cells": cells, "compared": compared, "differences": differences,
              "maps_dependent_differences": maps_dependent}
    args.output.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({"compared": compared, "differences": len(differences),
                      "maps_dependent_differences": len(maps_dependent)}))
    return 1 if differences else 0


if __name__ == "__main__":
    raise SystemExit(main())
