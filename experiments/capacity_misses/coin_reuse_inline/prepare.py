"""Package the inline client with the registered store-reuse guest and its exact 12 original workloads."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "coin_reuse"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build(original, inline, archive, registration, frozen):
    reg = json.loads((PRIOR / "registration.json").read_bytes())
    with original.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != reg["archive_sha256"]:
            raise ValueError("original registered archive required")
    package = runpy.run_path(str(HERE.parent / "aonohako_shortest_paths/prepare.py"))["package"]
    with tempfile.TemporaryDirectory(dir=archive.parent) as folder, tarfile.open(original) as source:
        root = Path(folder)
        prior_plan = json.load(source.extractfile("plan.json"))
        for name, h in reg["payload"].items():
            if name == "plan.json":
                continue
            dest = root / {"guest.py": "reuse_base.py", "reuse.so": "clean.so"}.get(name, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            member = source.getmember(name)
            data = source.extractfile(member).read()
            if digest(data) != h:
                raise ValueError("different original artifact " + name)
            dest.write_bytes(data)
            dest.chmod(member.mode & 0o777)
        shutil.copy2(inline, root / "inline.so")
        shutil.copy2(HERE / "guest.py", root / "guest.py")
        plan = dict(protocol=json.loads((HERE / "protocol.json").read_bytes()), cases=prior_plan["cases"],
                    original_archive=reg["archive_sha256"],
                    clients={k: digest((root / k).read_bytes()) for k in ("probe.so", "clean.so", "inline.so")},
                    source_sha256={k: digest((HERE / k).read_bytes()) for k in ("guest.py", "prepare.py", "inline.c", "CMakeLists.txt")})
        (root / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        package(root, archive, registration)
        shutil.copyfile(root / "plan.json", frozen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "inline", "archive", "registration", "frozen"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    build(a.original, a.inline, a.archive, a.registration, a.frozen)
