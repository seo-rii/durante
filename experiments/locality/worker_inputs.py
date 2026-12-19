"""Reproduce the 231 deadline pairs and 160 seeded inputs for ordinary worker runs.

Each packet contains the pinned reference, executable, stdin and correct answer.
An intentionally incorrect solver may have a different recorded stdout. The
shared and dynamic connectivity controls instead changed the judge's answer
for individual requests, so always use the original answer for those pairs.
"""
import argparse
import base64
import gzip
from pathlib import Path
from types import SimpleNamespace

from . import contest, corpus_inputs, corpus_transfer, default_model as model
from . import limit_stability, long_worker, revision, transfer_limits
from .archive_panel import digest, verified
from collect import require


# Ordered request hashes include the entire envelope and the common limits.
REQUESTS = "93d5ccae3af470000188a86bbe68319c2ec08ae8e671f3221557c4b91329f056"


def _checked(rows, packets):
    for row, (actual, binary, stdin, oracle) in zip(rows, packets, strict=True):
        require(model.fingerprint(actual) == model.fingerprint(row), "wrong worker registration or order")
        verified(binary, row["binary_sha256"])
        verified(stdin, row["input_sha256"])
        if "output" in row:
            verified(row["output"].encode(), row["expected_sha256"])
        verified(oracle, row.get("oracle_sha256", row["expected_sha256"]))
        yield row, binary, stdin, oracle


def inputs(args):
    original = limit_stability.references()
    later = limit_stability.references(additional=True)
    seeded = revision.read(corpus_transfer.ARCHIVE)["reference"]
    require(model.fingerprint(seeded) == corpus_transfer.REFERENCE, "different seeded worker registrations")
    rows = original + later + seeded
    require(len(rows) == len({r["case"] for r in rows}) ==
            len({(r["binary_sha256"], r["input_sha256"]) for r in rows}), "repeated worker case or pair")

    early = contest.registered(args.aonohako, args.payload, with_oracle=True)
    early.extend(transfer_limits.registered(args.aonohako, args.shared, args.dc, with_oracle=True))
    yield from _checked(original, early)
    del early

    # additional_inputs sets sources on its argument. Keep the caller's options intact.
    opts = SimpleNamespace(aonohako=args.aonohako, sources=args.aonohako, libdir=args.libdir)
    extra = ((r, binary, stdin, r["oracle"].encode())
             for r, binary, stdin in limit_stability.additional_inputs(later, opts))
    yield from _checked(later, extra)
    yield from _checked(seeded, corpus_inputs.inputs(seeded, opts, with_oracle=True))


def checked_packet(spec, body):
    artifact, = body["binaries"]
    require(body["lang"] == spec["language"] and body["entry_point"] == artifact["name"] == "Main",
            "wrong worker solver")
    binary = verified(base64.b64decode(artifact["data_b64"], validate=True), spec["binary_sha256"])
    require(binary.startswith(b"\x7fELF\x02\x01\x01") and binary[18:20] == b"\x3e\x00", "wrong ELF format")
    stdin = verified(body["stdin"].encode(), spec["input_sha256"])
    # For a wrong solver the judge's oracle differs from the stdout
    # we must see on a completed, unbounded direct execution.
    verified(body["expected_stdout"].encode(), spec.get("oracle_sha256", spec["expected_sha256"]))
    return spec, binary, stdin


def packets(path, rows, *, start=0):
    """Read a contiguous registration from checked packets, without rebuilding guests.

    Verify the complete request sequence before use and after streaming, including
    rows outside the requested slice. Decode and check only the selected guests.
    """
    require(start >= 0 and rows, "empty or invalid packet range")
    check_requests(path)
    hashes = []
    with gzip.open(path, "rb") as source:
        for index, line in enumerate(source):
            require(line.endswith(b"\n"), "truncated worker request")
            hashes.append(digest(line[:-1]))
            if not start <= index < start + len(rows):
                continue
            spec = rows[index - start]
            yield checked_packet(spec, model.decode_report(line))
    require(start + len(rows) <= len(hashes) and model.fingerprint(hashes) == REQUESTS,
            "worker requests changed during capture")


def write_requests(path, packets):
    hashes = []
    with gzip.open(path, "xb", compresslevel=1) as out:
        for row, binary, stdin, oracle in packets:
            case = dict(language=row["language"], stdin=stdin.decode(), expected_stdout=oracle.decode())
            body = long_worker.request(case, base64.b64encode(binary).decode(), True, long_worker.LIMIT,
                                       output_bytes=8 << 20)
            hashes.append(long_worker.digest(body))
            out.write(body + b"\n")
    return model.fingerprint(hashes)


def prepare(args):
    return write_requests(args.prepare, inputs(args))


def check_requests(path, *, count=391, expected=REQUESTS):
    with gzip.open(path, "rb") as stream:
        hashes = []
        for line in stream:
            require(line.endswith(b"\n"), "truncated worker request")
            hashes.append(long_worker.digest(line[:-1]))
    require(len(hashes) == count and model.fingerprint(hashes) == expected, "different registered worker requests")
    return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--prepare", type=Path)
    operation.add_argument("--check", type=Path)
    roots = ("aonohako", "libdir", "payload", "shared", "dc")
    for name in roots:
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.prepare:
        if any(getattr(args, key) is None for key in roots):
            parser.error("supply the Aonohako, libraries and three payload paths")
        require(prepare(args) == REQUESTS, "different reconstructed requests")
    print(check_requests(args.prepare or args.check))
