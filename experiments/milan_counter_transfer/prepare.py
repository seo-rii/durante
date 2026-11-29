"""Verify three immutable CI archives and build the deterministic Milan guest payload."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def build(assets, destination):
    proto = json.loads((HERE / "protocol.json").read_bytes())
    files = {name: (HERE / name).read_bytes() for name in ("protocol.json", "guest.py")}
    for label, arm in proto["arms"].items():
        path = assets / (label + ".zip")
        require(sha(path.read_bytes()) == arm["archive_sha256"], "different CI artifact: " + label)
        with zipfile.ZipFile(path) as archive:
            bundle = archive.read("bundle.tar.gz")
            result = json.loads(archive.read("results.json"))
        require(sha(bundle) == arm["bundle_sha256"] == result["package"]["archive_sha256"] and result["passed"],
                "bundle failed original validation")
        with tarfile.open(fileobj=io.BytesIO(bundle)) as archive:
            manifest = json.load(archive.extractfile("durante-bundle.json"))
            require(manifest["source_revision"] == arm["source_revision"] and manifest["source_tree"] == arm["source_tree"],
                    "bundle revision or source tree mismatch")
            for name, item in manifest["files"].items():
                member = archive.getmember(name)
                require(member.isfile() and member.mode == item["mode"] and member.size == item["bytes"]
                        and sha(archive.extractfile(member).read()) == item["sha256"], "bad bundle member: " + name)
        files[label + ".tar.gz"] = bundle
    corpus = assets / "corpus.zip"
    require(sha(corpus.read_bytes()) == proto["corpus"]["archive_sha256"], "different contest artifact")
    cases = {}
    with zipfile.ZipFile(corpus) as archive:
        report = json.loads(archive.read("contest-corpus/results.json"))
        for name, (problem, lang) in proto["targets"].items():
            files["targets/" + name] = archive.read(f"contest-corpus/build/{problem}/{lang}/sol")
            group, = [s for s in report["summaries"] if s["problem"] == problem and s["lang"] == lang]
            native, = [r for r in report["rows"] if (r["problem"], r["lang"], r["mode"]) == (problem, lang, "native")]
            prefix = f"contest-corpus/inputs/{problem}-full-"
            inp, = [p for p in archive.namelist() if p.startswith(prefix) and p.endswith(".in")]
            data, answer = archive.read(inp), archive.read(inp[:-3] + ".ans")
            require(not group["errors"] and group["input_sha256"] == sha(data) and group["tier"] == "full" and
                    native["output_ok"] and sha(answer) == native["stdout_sha256"], "corpus input or oracle mismatch")
            cases[name] = {}
            for size in proto["sizes"]:
                stdin, stdout = ((data, answer) if size == "full" else
                                 tuple(proto["minimal"][problem][k].encode() for k in ("stdin", "stdout")))
                member = f"inputs/{problem}-{size}"
                files[member] = stdin
                cases[name][size] = dict(input=member, stdin_sha256=sha(stdin), stdout_sha256=sha(stdout))
    files["cases.json"] = json_bytes(cases)
    with destination.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as out:
            for name, data in sorted(files.items()):
                item = tarfile.TarInfo(name)
                item.size = len(data)
                item.mode = 0o755 if name.startswith("targets/") else 0o644
                out.addfile(item, io.BytesIO(data))
    return dict(payload_sha256=sha(destination.read_bytes()), members={name: sha(data) for name, data in files.items()},
                cases=cases)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assets", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--registration", type=Path, required=True)
    args = cli.parse_args()
    args.registration.write_bytes(json_bytes(build(args.assets, args.destination)))
