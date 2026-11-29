"""Package a new block diagnostic alongside the registered edit-width matrix."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
WIDTH = "bc18f036054bad5aa47774234f7732ee5ac896b40e92add7e52830859c004361"


def digest(data):
    return sha256(data).hexdigest()


def build(original, client, extension_dir, archive):
    if digest(original.read_bytes()) != WIDTH:
        raise ValueError("different width experiment")
    package = runpy.run_path(str(HERE.parent / "aonohako_shortest_paths/prepare.py"))["package"]
    proto = json.loads((HERE / "protocol.json").read_bytes())
    with tempfile.TemporaryDirectory(dir=archive.parent) as temporary, tarfile.open(original) as src:
        root = Path(temporary)
        prior = json.load(src.extractfile("plan.json"))
        cases = {f"{size}-{name}": prior["cases"][f"{size}-{name}"]
                 for size in proto["inputs"] for name in proto["solvers"]}
        for key in proto["inputs"]:
            if prior["cases"][f"{key}-s16a64"]["elf_sha256"] != cases[f"{key}-full16"]["elf_sha256"]:
                raise ValueError("unexpected original candidate identity")
        for m in src:
            if m.name in ("guest.sh", "base_guest.py", "probe.so", "reuse_guest.py") or m.name.startswith((
                    "dynamorio/", "inputs/")) or m.name.startswith("bin/") and m.name[4:] in cases:
                out = root / ("guest.py" if m.name == "reuse_guest.py" else m.name)
                out.parent.mkdir(exist_ok=True, parents=True)
                out.write_bytes(src.extractfile(m).read())
                out.chmod(m.mode & 0o777)
        for name in ("libdrx.so", "libdrreg.so"):
            shutil.copyfile(extension_dir / name, root / "dynamorio/ext/lib64/release" / name)
        # The original two-client guest calls its additional diagnostic reuse.so.
        shutil.copyfile(client, root / "reuse.so")
        clients = {name:digest((root / name).read_bytes()) for name in ("probe.so", "reuse.so")}
        plan = dict(protocol=proto, cases=cases, clients=clients, original_archive=WIDTH,
                    source_sha256={name:digest((HERE / name).read_bytes()) for name in
                                   ("client.c","prepare.py","CMakeLists.txt","fixture.S","test_fixture.py")})
        frozen = (json.dumps(plan, indent=2) + "\n").encode()
        (root / "plan.json").write_bytes(frozen)
        package(root, archive, HERE / "registration.json")
        (HERE / "frozen.json").write_bytes(frozen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("width_archive", "client", "sdk_extension_dir", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.width_archive, args.client, args.sdk_extension_dir, args.destination)
