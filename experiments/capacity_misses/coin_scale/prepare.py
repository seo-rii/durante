"""Package two static coin-change programs and the registered ordinary instruction collector."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CAP = HERE.parent
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def encoded(target, coins):
    return f"{target} {len(coins)}\n{' '.join(str(c) for c in coins)}\n".encode()


def oracle(target, coins):
    # With powers of three, swapping three coins for the next denomination
    # improves every representation. The largest denomination is unrestricted.
    if coins != [3**i for i in range(len(coins))]:
        raise ValueError("oracle requires successive powers of three")
    count = 0
    for coin in reversed(coins):
        used, target = divmod(target, coin)
        count += used
    return f"{count}\n".encode()


def build(tools, output, registration, frozen, compiler):
    package = runpy.run_path(str(CAP / "aonohako_shortest_paths/prepare.py"))
    source = json.loads((CAP / "path_mwis/registration.json").read_bytes())["payload"]
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    coins = protocol["denominations"]
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        root = Path(temporary)
        for name, expected in source.items():
            if name == "guest.sh" or name == "original.so" or name.startswith("dynamorio/"):
                package["checked"](tools / name, expected)
                dest = root / ("probe.so" if name == "original.so" else name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tools / name, dest)
        shutil.copyfile(CAP / "graph_stage_cost/guest.py", root / "guest.py")
        (root / "inputs").mkdir()
        (root / "bin").mkdir()
        cases = {}
        for solver in protocol["solvers"]:
            flag = ["-DCOIN_FIRST"] if solver == "coin-first" else []
            for label, target in protocol["targets"].items():
                name = f"{solver}-{label}"
                path = root / "bin" / name
                if label == "low":
                    subprocess.run([compiler, *FLAGS, *flag, HERE / "coin.cpp", "-o", path], check=True)
                else:
                    path.hardlink_to(root / "bin" / f"{solver}-low")
                data = encoded(target, coins)
                expected = oracle(target, coins)
                if subprocess.check_output([path], input=data, timeout=10) != expected:
                    raise ValueError("wrong solver answer: " + name)
                (root / "inputs" / label).write_bytes(data)
                cases[name] = dict(stdin=f"inputs/{label}", stdin_sha256=sha256(data).hexdigest(),
                                   expected_sha256=sha256(expected).hexdigest(), elf_sha256=sha256(path.read_bytes()).hexdigest())
        plan = dict(protocol=protocol, cases=cases, client_sha256=source["original.so"], compile_flags=FLAGS,
                    compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip(),
                    source_sha256={n: sha256((HERE / n).read_bytes()).hexdigest() for n in ("coin.cpp", "prepare.py")})
        (root / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        package["package"](root, output, registration)
        shutil.copyfile(root / "plan.json", frozen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("registration", type=Path)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    build(args.tools, args.archive, args.registration, args.frozen, args.compiler)
