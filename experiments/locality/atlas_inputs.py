"""Rebuild the entire native subset of Aonohako's Atlas registration.

The twelve original manifests, including their packet locations, and the
native labels are fixed before reading any executable. The native-transfer
archive replaces the original temporary directory for those 96 packets.
"""
import argparse
import json
from pathlib import Path
import tarfile
from types import SimpleNamespace

from . import default_model as model, native_panel, worker_inputs
from collect import require


LEGACY = "c1dd57fad2a3f45c1d71ae31d8ad92342f492f1df8190df72f6c3d7388206c21"
REFERENCE = "8332109ba21e82f31155b03a1d9aa92b4a390b46a3598602bcaf7d2d2c69962d"
REQUESTS = "b91052e2ce00cc50784ebaa2db905531b7eabf00ba4b768b1f8b128e7189889a"
COUNT = 2150


def registrations(root):
    records = []
    for kind, count, digest in (("legacy", 4, LEGACY), ("new", 8, native_panel.MANIFESTS["atlas"])):
        files = [root / "manifests" / f"{kind}-{n:02d}.json" for n in range(count)]
        raw = [path.read_bytes() for path in files]
        native_panel.frozen(b"".join(bytes.fromhex(native_panel.sha(b)) for b in raw), digest)
        for path, data in zip(files, raw, strict=True):
            for spec in model.decode_report(data)["rows"]:
                if spec["language"] in ("CPP20", "RUST2024"):
                    require(spec["panel"] == kind and spec["entry_point"] == "Main"
                            and set(spec["artifact_digests"]) == {"Main"}, "unsupported original packet")
                    records.append(dict(spec, shard=path.stem))
    cases = {r["case_id"]: r for r in records}
    require(len(cases) == len(records) == COUNT, "wrong native Atlas registration")
    samples = native_panel.timings(SimpleNamespace(atlas=root), "atlas", cases)
    return [(dict(case=r["case_id"], panel=r["panel"], shard=r["shard"], problem=r["problem"],
                  language=r["language"], binary_sha256=r["artifact_digests"]["Main"],
                  **{k: r[k] for k in ("request_sha256", "input_sha256", "expected_sha256", "source_sha256")},
                  gce_samples_ns=samples[r["case_id"]]), r) for r in records]


def packets(registered, root, transfer):
    with tarfile.open(transfer / "gce/native-transfer.requests.tar") as archive:
        for row, spec in registered:
            name = row["case"] + ".json.gz"
            path = Path(spec["packet_file"])
            require(path.name == name, "wrong packet name")
            if path.parent.name == "native-transfer":
                raw = archive.extractfile(name).read()
            else:
                if row["panel"] == "new":
                    path = root / spec["algorithm_bank"] / "wires" / name
                raw = path.read_bytes()
            yield row, *native_panel.checked_input(raw, spec)


def read_reference(path):
    rows = model.decode_report(path.read_bytes())
    require(model.fingerprint(rows) == REFERENCE, "different Atlas labels")
    return rows


def check(path):
    read_reference(Path(str(path) + ".reference"))
    return worker_inputs.check_requests(path, count=COUNT, expected=REQUESTS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--check", type=Path)
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--transfer", type=Path)
    args = parser.parse_args()
    if args.prepare:
        if not args.atlas or not args.transfer:
            parser.error("supply both the Atlas and native-transfer archives")
        registered = registrations(args.atlas)
        rows = [row for row, _ in registered]
        require(model.fingerprint(rows) == REFERENCE, "different Atlas labels")
        requests = packets(registered, args.atlas, args.transfer)
        require(worker_inputs.write_requests(args.prepare, requests) == REQUESTS, "different worker packets")
        with Path(str(args.prepare) + ".reference").open("x") as out:
            json.dump(rows, out, separators=(",", ":"))
    print(check(args.prepare or args.check))
