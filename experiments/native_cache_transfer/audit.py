"""Independently bind the compressed per-PC output and exact stdout to all simulator receipts."""

import argparse
from collections import defaultdict
from hashlib import sha256
import gzip
import io
import json
from pathlib import Path
import re
import tarfile


HERE = Path(__file__).resolve().parent
EVENTS = "Ir Dr Dw I1mr D1mr D1mw ILmr DLmr DLmw Bc Bcm Bi Bim".split()
GEOMETRY = {"I1 cache: 32768 B, 64 B, 8-way associative", "D1 cache: 32768 B, 64 B, 8-way associative",
            "LL cache: 33554432 B, 64 B, 16-way associative"}
REF_SHA = "a3dc9170ef3792e62f0bd18fdc57f81d78f0054e725edf63cc1351fdf77ea368"


def digest(raw):
    return sha256(raw).hexdigest()


def scan_profile(data):
    header = defaultdict(list)
    for line in io.BytesIO(data):
        key, separator, value = line.rstrip(b"\n").partition(b": ")
        if separator and key in (b"desc", b"events", b"positions", b"summary", b"totals"):
            header[key.decode()].append(value.decode("ascii"))
    events, = header["events"]
    positions, = header["positions"]
    if events.split() != EVENTS or "instr" not in positions.split() or not GEOMETRY.issubset(header["desc"]):
        raise ValueError("unexpected cache configuration, event names or instruction position mode")
    summary, = header["summary"]
    totals, = header["totals"]
    def counters(text):
        values = list(map(int, text.split()))
        if not 0 < len(values) <= len(EVENTS) or min(values) < 0:
            raise ValueError("invalid Callgrind summary")
        return dict(zip(EVENTS, values + [0] * (len(EVENTS) - len(values)), strict=True))
    return counters(summary), counters(totals)


def audit(raw_archive, catalog, refs):
    members = defaultdict(set)
    with tarfile.open(raw_archive, mode="r|*") as tar:
        for entry in tar:
            if entry.isdir():
                continue
            path = re.fullmatch(r"raw/(pilot|mixed|short)/([a-z0-9-]+)/(stdout.gz|stderr.gz|valgrind.log.gz|callgrind.out.gz|receipt.json)", entry.name)
            if not path or not entry.isfile():
                raise ValueError(f"unexpected archive member {entry.name}")
            cohort, short_name, leaf = path.groups()
            name = cohort + "/" + short_name
            record = catalog[name]
            if leaf in members[name]:
                raise ValueError(f"{name}: duplicate raw archive member")
            members[name].add(leaf)
            encoded = tar.extractfile(entry).read()
            if leaf == "receipt.json":
                if json.loads(encoded) != record:
                    raise ValueError(f"{name}: independent receipt catalog mismatch")
                continue
            binding = record["raw"][leaf.removesuffix(".gz")]
            raw = gzip.decompress(encoded)
            if (len(raw), digest(raw), digest(encoded)) != (binding["bytes"], binding["sha256"], binding["gzip_sha256"]):
                raise ValueError(f"{name}/{leaf}: raw-file binding mismatch")
            if record["status"] == "complete":
                if leaf == "stdout.gz" and digest(raw) != refs[name]["expected_sha256"]:
                    raise ValueError(f"{name}: actual stdout hash mismatch")
                if leaf == "callgrind.out.gz":
                    summary, totals = scan_profile(raw)
                    if summary != record["events"] or totals != record["raw_totals"]:
                        raise ValueError(f"{name}: canonical events differ from raw file")
    for name, r in catalog.items():
        if "raw" in r:
            expected = {leaf+".gz" for leaf in r["raw"]} | {"receipt.json"}
            if members[name] != expected:
                raise ValueError(f"{name}: missing or extra raw files")
        if r["status"] == "complete":
            if not {"stdout.gz", "callgrind.out.gz"} <= members[name]:
                raise ValueError(f"{name}: missing required raw observations")
            if r["returncode"] != 0 or r["tool_cpu_ns"] != r["tool_user_ns"] + r["tool_system_ns"]:
                raise ValueError(f"{name}: incomplete final process accounting")
    return dict(cases=len(catalog), complete=sum(r["status"] == "complete" for r in catalog.values()),
                raw_files=sum(map(len, members.values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("events", type=Path)
    parser.add_argument("references", type=Path)
    args = parser.parse_args()
    raw_refs = args.references.read_bytes()
    if digest(raw_refs) != REF_SHA:
        raise SystemExit("registered references differ")
    refs, catalog = json.loads(raw_refs), json.loads(args.events.read_bytes())
    if set(catalog) != set(refs):
        raise SystemExit("missing registered case")
    print(json.dumps(audit(args.archive, catalog, refs), indent=2, sort_keys=True))
