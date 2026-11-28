"""Build the accumulator and package it with the original coin-change binaries and collector."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
CAP = HERE.parent
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def case_data(target, base):
    coins = [base ** k for k in range(6)]
    data = f"{target} {len(coins)}\n{' '.join(map(str, coins))}\n".encode()
    # Every base equal smaller coins can be exchanged for one larger coin.
    remaining = target
    answer = 0
    for coin in reversed(coins):
        used, remaining = divmod(remaining, coin)
        answer += used
    return data, f"{answer}\n".encode()


def build(source, archive, compiler):
    old = json.loads((CAP / "coin_scale/registration.json").read_bytes())
    proto = json.loads((HERE / "protocol.json").read_bytes())
    if sha256(source.read_bytes()).hexdigest() != old["archive_sha256"]:
        raise ValueError("unexpected original coin workload archive")
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        tmp = Path(tmp)
        root = tmp / "guest"
        (root / "bin").mkdir(parents=True)
        (root / "inputs").mkdir()
        solvers = {}
        with tarfile.open(source) as packed:
            for name, digest in old["payload"].items():
                if name.startswith("bin/") and name.endswith("-beyond"):
                    solver = Path(name).name.removesuffix("-beyond")
                    dest = tmp / solver
                    solvers[solver] = dest
                elif name.startswith("dynamorio/") or name in ("probe.so", "guest.sh", "guest.py"):
                    dest = root / name
                else:
                    continue
                member = packed.getmember(name)
                data = packed.extractfile(member).read()
                if sha256(data).hexdigest() != digest:
                    raise ValueError("different registered input: " + name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                dest.chmod(member.mode)
        solvers["accumulator"] = tmp / "accumulator"
        subprocess.run([compiler, *FLAGS, HERE / "accumulator.cpp", "-o", solvers["accumulator"]], check=True)
        cases = {}
        for target in proto["targets"]:
            for base in proto["bases"]:
                data, answer = case_data(target, base)
                label = f"n{target}-b{base}"
                inp = root / "inputs" / label
                inp.write_bytes(data)
                for solver in proto["solvers"]:
                    elf = solvers[solver]
                    if subprocess.check_output([elf], input=data, timeout=20) != answer:
                        raise ValueError("invalid answer for " + solver)
                    name = solver + "-" + label
                    (root / "bin" / name).hardlink_to(elf)
                    cases[name] = dict(stdin=f"inputs/{label}", stdin_sha256=sha256(data).hexdigest(),
                                       expected_sha256=sha256(answer).hexdigest(),
                                       elf_sha256=sha256(elf.read_bytes()).hexdigest())
        plan = dict(protocol=proto, cases=cases, client_sha256=old["payload"]["probe.so"],
                    compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip(),
                    compile_flags=FLAGS, source_sha256=sha256((HERE / "accumulator.cpp").read_bytes()).hexdigest())
        (root / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        package = runpy.run_path(str(CAP / "aonohako_shortest_paths/prepare.py"))["package"]
        package(root, archive, HERE / "registration.json")
        shutil.copy2(root / "plan.json", HERE / "frozen.json")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--compiler", default="g++")
    args = cli.parse_args()
    build(args.source, args.archive, args.compiler)
