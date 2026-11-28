"""Reuse the exact #145 workload and both collectors; add only inputs, schedule and dispatcher."""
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
BASE = "8b62463c3b18a961efafc50fc522179c4bd45de588758510d8160b6d20a17958"


def case_data(target, base):
    denoms = [base**i for i in range(6)]
    data = f"{target} 6\n" + " ".join(map(str, denoms)) + "\n"
    answer = 0
    for c in reversed(denoms):
        used, target = divmod(target, c)
        answer += used
    return data.encode(), f"{answer}\n".encode()


def build(source, archive):
    if sha256(source.read_bytes()).hexdigest() != BASE:
        raise ValueError("unexpected source archive")
    proto = json.loads((HERE / "protocol.json").read_bytes())
    pack = runpy.run_path(str(CAP / "aonohako_shortest_paths/prepare.py"))
    with tempfile.TemporaryDirectory(dir=archive.parent) as temporary, tarfile.open(source) as src:
        tmp = Path(temporary)
        root = tmp / "guest"
        (root / "bin").mkdir(parents=True)
        (root / "inputs").mkdir()
        frozen = json.load(src.extractfile("plan.json"))
        for member in src:
            name = member.name
            if name in ("guest.sh", "probe.so", "reuse.so", "base_guest.py") or name.startswith("dynamorio/"):
                dest = root / name
            elif name == "guest.py":
                dest = root / "reuse_guest.py"
            else:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.extractfile(member).read())
            dest.chmod(member.mode)
        shutil.copy2(HERE / "guest.py", root / "guest.py")
        cases = {}
        for label, inp in proto["inputs"].items():
            data, answer = case_data(inp["target"], inp["base"])
            stdin = "inputs/" + label
            (root / stdin).write_bytes(data)
            for solver in proto["solvers"]:
                name = label + "-" + solver
                binary = tmp / solver
                source_name = "train-" + solver
                if not binary.exists():
                    binary.write_bytes(src.extractfile("bin/" + source_name).read())
                    binary.chmod(0o755)
                digest = sha256(binary.read_bytes()).hexdigest()
                if digest != frozen["cases"][source_name]["elf_sha256"] or subprocess.check_output([binary], input=data, timeout=15) != answer:
                    raise ValueError("different executable or incorrect answer for " + name)
                (root / "bin" / name).hardlink_to(binary)
                cases[name] = dict(stdin=stdin, stdin_sha256=sha256(data).hexdigest(),
                                   expected_sha256=sha256(answer).hexdigest(), elf_sha256=digest)
        plan = dict(protocol=proto, cases=cases, clients=frozen["clients"], source_archive_sha256=BASE)
        (root / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        pack["package"](root, archive, HERE / "registration.json")
        shutil.copy2(root / "plan.json", HERE / "frozen.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("archive", type=Path)
    args = p.parse_args()
    build(args.source, args.archive)
