"""Build the guest archive from the original coin study, new diagnostic, and independently compiled control ELF."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
CONTROL = "9e108b0d141214314af8425125d2f238625aef08d756bf7321478100395979de"


def coin_input(size, base):
    coins = [base**i for i in range(6)]
    data = f"{size} 6\n" + " ".join(map(str, coins)) + "\n"
    remaining, answer = size, 0
    for coin in reversed(coins):
        used, remaining = divmod(remaining, coin)
        answer += used
    return data.encode(), f"{answer}\n".encode()


def digest(data):
    return sha256(data).hexdigest()


def build(original, client, accumulator, archive, registration, frozen):
    package = runpy.run_path(str(HERE.parent / "aonohako_shortest_paths/prepare.py"))
    prior = json.loads((HERE.parent / "coin_scale/registration.json").read_bytes())["payload"]
    proto = json.loads((HERE / "protocol.json").read_bytes())
    if digest(accumulator.read_bytes()) != CONTROL:
        raise ValueError("unexpected accumulator binary")
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        root = Path(tmp)
        for name, h in prior.items():
            if name.startswith("dynamorio/") or name in ("probe.so", "guest.sh", "guest.py"):
                source = original / name
                package["checked"](source, h)
                dest = root / ("base_guest.py" if name == "guest.py" else name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        shutil.copy2(HERE / "guest.py", root / "guest.py")
        shutil.copy2(client, root / "reuse.so")
        (root / "bin").mkdir()
        (root / "inputs").mkdir()
        cases = {}
        for label, spec in proto["inputs"].items():
            data, expected = coin_input(spec["target"], spec["base"])
            stdin = "inputs/" + label
            (root / stdin).write_bytes(data)
            for solver in proto["solvers"]:
                name = f"{label}-{solver}"
                binary = accumulator if solver == "accumulator" else original / "bin" / (solver + "-high")
                elf = CONTROL if solver == "accumulator" else prior["bin/" + solver + "-high"]
                package["checked"](binary, elf)
                shutil.copy2(binary, root / "bin" / name)
                cases[name] = dict(stdin=stdin, stdin_sha256=digest(data), expected_sha256=digest(expected), elf_sha256=elf)
        plan = dict(protocol=proto, cases=cases,
                    clients={k: digest((root / k).read_bytes()) for k in ("probe.so", "reuse.so")},
                    source_sha256={k:digest((HERE / k).read_bytes()) for k in ("probe.c", "CMakeLists.txt", "guest.py", "prepare.py")})
        (root / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        package["package"](root, archive, registration)
        shutil.copyfile(root / "plan.json", frozen)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("original", "client", "accumulator", "archive", "registration", "frozen"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    build(a.original, a.client, a.accumulator, a.archive, a.registration, a.frozen)
