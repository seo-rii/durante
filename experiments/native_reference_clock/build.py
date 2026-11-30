"""Recover the original coin ELFs and build the submitted RMQ/graph ELFs and fixed reference."""
import argparse
import hashlib
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock.model import load_model
from experiments.native_reference_clock.corpus import GENERATED, SUBMISSIONS

JUDGE_COMMIT = "da453634c8ae79b5df488d6f6fad2306f6c0aaec"
JUDGE_FOLDER = "docs/durante/gce-qualified-judge"
SOURCES = {
    "corpus.py": "9dab7bc2a7dd09b3f418508cf9b62ea7863d2bb54e96bfcbd45cecebb494f895",
    "corpus/generator.hpp": "c5e679f444f03ebc629d0d903be911ecaf7ddd05423a0db93dc14de1dcbbfd3b",
    "corpus/range_min.cpp": "ed800265094ce599bf8cfa9b7c6b097e40bb092ffbc4f4af9454f9aada16bf03",
    "corpus/shortest_paths.cpp": "78db3c66d55db8e4090bb95f90c9d954d4f4c47814bc8e967810528087da8c78",
}
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2", "-Wl,--build-id=none"]


def build(registered_files, judge_sources, output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        for name, expected in SOURCES.items():
            raw = subprocess.check_output(["git", "-C", judge_sources, "show", f"{JUDGE_COMMIT}:{JUDGE_FOLDER}/{name}"])
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(f"unexpected source for {name}")
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        oracles = runpy.run_path(str(root / "corpus.py"))["ORACLES"]
        for name, problem, params, gold in GENERATED:
            if oracles[problem](*params) != gold:
                raise ValueError(f"unexpected oracle answer for {name}")
        for problem, solvers in SUBMISSIONS.items():
            for index, solver in enumerate(solvers, start=1):
                subprocess.run(["g++-12", *FLAGS, f"-DSOLUTION={index}", root / "corpus" / f"{problem}.cpp",
                                "-o", output / solver], check=True)
    for digest, row in load_model()["solvers"].items():
        solver = row["solver"]
        source = registered_files / "bin" / solver
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError(f"unexpected registered coin solver {solver}")
        shutil.copy2(source, output / solver)
    subprocess.run(["g++-12", *FLAGS, HERE / "reference.cpp", "-o", output / "reference"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("registered-files", "judge-sources", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    build(args.registered_files, args.judge_sources, args.output)
