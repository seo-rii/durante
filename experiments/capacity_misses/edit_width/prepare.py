"""Build matched CPP20 edit kernels with registered inputs and collectors."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PROBE_ARCHIVE = "dade602c73756a7809891175dcab696011952c34131bd094c77e0c7ceb650580"
EDIT_ARCHIVE = "9a009e8c13eea7e53c657ca9c96b034d01da10e91d264d7ca2ed118e56b08e57"
EDIT_GENERATOR = "2a161fd71a43213386c6409a6b38796e5772af0502320321c60e78f6839477b8"
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inputs(protocol, reference_plan, tools):
    result = {}
    for name, spec in protocol["inputs"].items():
        if "prior" in spec:
            prior = reference_plan["inputs"]["edit-memory"][spec["prior"]]
            data = prior["stdin"]
            answer = prior["expected_stdout"]
        else:
            a, b = [tools["text"](spec[k], spec["seed_"+k], spec["alphabet"]) for k in ("first", "second")]
            data = f"{a}\n{b}\n"
            answer = f"{tools['bit_distance'](a, b)}\n"
        a, b = data.splitlines()
        if answer != f"{tools['bit_distance'](a, b)}\n":
            raise ValueError("edit oracle disagrees")
        result[name] = data.encode(), answer.encode()
    return result


def build(probe_archive, edit_overlay, edit_prepare, destination, compiler):
    for path, expected in ((probe_archive, PROBE_ARCHIVE), (edit_overlay, EDIT_ARCHIVE), (edit_prepare, EDIT_GENERATOR)):
        if sha(path.read_bytes()) != expected:
            raise ValueError("unexpected registered artifact " + str(path))
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    tools = runpy.run_path(str(edit_prepare))
    package = runpy.run_path(str(HERE.parent / "aonohako_shortest_paths/prepare.py"))["package"]
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp, tarfile.open(probe_archive) as probe, tarfile.open(edit_overlay) as edit:
        tmp = Path(temp)
        root = tmp / "payload"
        (root / "bin").mkdir(parents=True)
        (root / "inputs").mkdir()
        for member in probe:
            if member.name.startswith("dynamorio/") or member.name in ("base_guest.py", "reuse_guest.py", "guest.sh", "probe.so"):
                out = root / member.name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(probe.extractfile(member).read())
                out.chmod(member.mode)
        shutil.copyfile(HERE / "guest.py", root / "guest.py")
        original = json.load(edit.extractfile("plan.json"))
        cases = inputs(protocol, original, tools)
        binaries = {}
        for solver in protocol["anchors"]:
            exe = tmp / solver
            elf = edit.extractfile("bin/" + solver).read()
            if sha(elf) != original["binaries"][solver]:
                raise ValueError("different original binary")
            exe.write_bytes(elf)
            exe.chmod(0o755)
            binaries[solver] = exe
        edges = [(b"\n\n", b"0\n"), (b"kitten\nsitting\n", b"3\n")]
        for size in (65534, 65535, 65536, 65537):
            long = b"a"*size
            for short in (b"", b"aa"):
                ans = str(size-len(short)).encode()+b"\n"
                edges.extend([(long+b"\n"+short+b"\n", ans), (short+b"\n"+long+b"\n", ans)])
        for solver, (cell, arith, carry) in protocol["controls"].items():
            exe = tmp / solver
            subprocess.run([compiler, *FLAGS, f"-DCELL_BITS={cell}", f"-DARITH_BITS={arith}", f"-DCARRY_LEFT={carry}",
                            HERE / "matched.cpp", "-o", exe], check=True)
            for data, expected in edges:
                if subprocess.check_output([exe], input=data, timeout=10) != expected:
                    raise ValueError("boundary answer differs for " + solver)
            binaries[solver] = exe
        matrix = {}
        for name, (data, expected) in cases.items():
            stdin = "inputs/" + name
            (root / stdin).write_bytes(data)
            for solver, exe in binaries.items():
                if subprocess.check_output([exe], input=data, timeout=15) != expected:
                    raise ValueError("incorrect edit distance")
                key = name + "-" + solver
                (root / "bin" / key).hardlink_to(exe)
                matrix[key] = dict(stdin=stdin, stdin_sha256=sha(data), expected_sha256=sha(expected),
                                   elf_sha256=sha(exe.read_bytes()))
        plan = dict(protocol=protocol, cases=matrix, clients={"probe.so":sha((root / "probe.so").read_bytes())},
                    source_sha256=sha((HERE / "matched.cpp").read_bytes()), flags=FLAGS,
                    compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip(),
                    source_artifacts=[PROBE_ARCHIVE, EDIT_ARCHIVE, EDIT_GENERATOR])
        frozen = (json.dumps(plan, indent=2) + "\n").encode()
        (root / "plan.json").write_bytes(frozen)
        package(root, destination, HERE / "registration.json")
        (HERE / "frozen.json").write_bytes(frozen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("probe_archive", "edit_overlay", "edit_prepare", "destination"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    build(args.probe_archive, args.edit_overlay, args.edit_prepare, args.destination, args.compiler)
