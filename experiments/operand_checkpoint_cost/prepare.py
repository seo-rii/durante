"""Prepare a deterministic overlay on the registered connectivity_latency guest."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "connectivity_latency"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write_payload(files, output):
    with output.open("wb") as out, gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as archive:
            for name, data in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name.startswith("bin/") or name.endswith(("/drrun", "/libdynamorio.so")) else 0o644
                archive.addfile(info, io.BytesIO(data))


def prepare(base, ref, candidate, candidate_commit, output):
    reg = json.loads((PRIOR / "registration.json").read_bytes())
    assert digest(base.read_bytes()) == reg["archive_sha256"]
    hashes = {i["file"]: i["sha256"] for i in reg["files"]}
    with tarfile.open(base) as archive:
        files = {k: archive.extractfile(k).read() for k in hashes}
    assert all(digest(files[k]) == v for k, v in hashes.items())
    files["prior_guest.py"] = files.pop("guest.py")
    del files["runtime/lib/libdurante.so"]
    for name in ("paired.py", "guest.py"):
        files[name] = (HERE / name).read_bytes()
    for arm, client in (("client-a", ref), ("client-b", candidate)):
        files[arm + "/lib/libdurante.so"] = client.read_bytes()
    assert files["client-a/lib/libdurante.so"] != files["client-b/lib/libdurante.so"]
    write_payload(files, output)
    return dict(reference_commit="f85b64040fe334b7b0bc73791f5d64b2cabd6e2c", candidate_commit=candidate_commit,
                parent_payload_sha256=reg["archive_sha256"], archive_sha256=digest(output.read_bytes()),
                files=[dict(file=k, sha256=digest(v)) for k, v in sorted(files.items())])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "reference_client", "candidate_client", "candidate_commit", "output", "registration"):
        parser.add_argument(key)
    args = parser.parse_args()
    reg = prepare(Path(args.base), Path(args.reference_client), Path(args.candidate_client), args.candidate_commit, Path(args.output))
    Path(args.registration).write_text(json.dumps(reg, sort_keys=True, indent=2) + "\n")
