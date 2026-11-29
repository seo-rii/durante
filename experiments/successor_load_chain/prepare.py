"""Build the prospective solvers and deterministic guest overlay from the enrolled #156 archive."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
FLAGS = ["-std=c++20", "-O2", "-march=x86-64-v2", "-fno-tree-vectorize", "-fno-unroll-loops",
         "-static", "-s", "-Wl,--build-id=none"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(parent, include_dir, output):
    plan = json.loads((HERE/"protocol.json").read_bytes())
    if digest(parent.read_bytes()) != plan["parent_payload_sha256"] or digest((include_dir/"common.hpp").read_bytes()) != plan["common_header_sha256"]:
        raise ValueError("different original overlay or common.hpp")
    with tarfile.open(parent) as source:
        files = {m.name: source.extractfile(m).read() for m in source if m.isfile() and
                 (m.name.startswith(("inputs/", "sdk/")) or m.name == "libaccess_sample.so")}
        before = json.load(source.extractfile("protocol.json"))
    with tempfile.TemporaryDirectory() as temp:
        for lanes in plan["lanes"]:
            name = "bin/walk" + str(lanes)
            elf = Path(temp)/"solver"
            subprocess.run(["g++", *FLAGS, f"-DLANES={lanes}", "-I", include_dir, HERE/"queries.cpp", "-o", elf], check=True)
            files[name] = elf.read_bytes()
    for name in ("guest.py", "protocol.json"):
        files[name] = (HERE/name).read_bytes()
    files["fixtures.json"] = (json.dumps(before["inputs"], indent=2)+"\n").encode()
    with output.open("wb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.mode = 0o755 if name.startswith("bin/") or name.endswith(("drrun", ".so")) else 0o644
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
    return {"archive_sha256": digest(output.read_bytes()),
            "files": [{"file": k, "sha256": digest(v)} for k, v in sorted(files.items())],
            "sources": [{"file": n, "sha256": digest((HERE/n).read_bytes())}
                        for n in ("queries.cpp", "chain.py", "prepare.py")]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("parent", "include_dir", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    print(json.dumps(prepare(args.parent, args.include_dir, args.output), indent=2))
