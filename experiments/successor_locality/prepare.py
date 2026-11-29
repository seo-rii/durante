"""Rebuild the small guest payload from the two parent experiment artifacts."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

from manifest import enrolled

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def assemble(successor, sdk, sampler):
    p, protocol_bytes = enrolled("protocol.json", "tools")
    for name, path in (("successor_payload", successor), ("runtime_bundle", sdk)):
        if sha(path.read_bytes()) != p[name]:
            raise ValueError(f"different parent archive: {name}")
    files = {"guest.py": (HERE / "guest.py").read_bytes(),
             "protocol.json": protocol_bytes,
             "libaccess_sample.so": sampler.read_bytes()}
    with tarfile.open(successor) as src:
        plan = json.load(src.extractfile("plan.json"))
        for solver in p["solvers"]:
            name = "bin/" + solver
            files[name] = src.extractfile(name).read()
        for k, v in p["inputs"].items():
            case = plan["inputs"][k]
            files["inputs/" + k] = case["stdin"].encode()
            if sha(files["inputs/" + k]) != v["stdin"] or sha(case["expected_stdout"].encode()) != v["stdout"]:
                raise ValueError(f"different fixture: {k}")
    with tarfile.open(sdk) as src:
        for name in p["tools"]:
            if name.startswith("sdk/"):
                files[name] = src.extractfile(name).read()
    wanted = dict(p["tools"], **{"bin/" + name: v for name, v in p["solvers"].items()})
    if any(sha(files[k]) != v for k, v in wanted.items()):
        raise ValueError("different solver or diagnostic tool")
    return files


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("successor", "sdk", "sampler", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    files = assemble(args.successor, args.sdk, args.sampler)
    with args.output.open("wb") as dest, gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as out:
            for name, data in sorted(files.items()):
                member = tarfile.TarInfo(name)
                member.mode = 0o755 if name.startswith("bin/") or name.endswith(("drrun", ".so")) else 0o644
                member.size = len(data)
                out.addfile(member, io.BytesIO(data))
    print(json.dumps(dict(archive_sha256=sha(args.output.read_bytes()), expected_rows=45,
                          payload=[dict(file=k, sha256=sha(v)) for k, v in sorted(files.items())]), indent=2))


if __name__ == "__main__":
    main()
