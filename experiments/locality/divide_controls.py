"""Replay the seven assembly controls from the Milan GCD experiment.

Use its registered operand dependencies, input orders and loop termination
contrasts. The three Rust workloads and historical clock prices are excluded.
"""
from collections import defaultdict
from statistics import median
from struct import Struct

from . import child_samples, default_model as model, mixed_transfer
from .archive_panel import verified
from .working_set import registered
from collect import require

ARCHIVE = model.HERE / "divide-controls.json.gz"
REFERENCE = "9ef18e10847ccbb4c635748ccced786180bae8471272ab7d3825bc4092691e40"
PINS = ("gce-gcd-controls",
        "5a824c681aa1feb68b8730e792d5b7305bcdca8bc76036fcb905949a27cf279a",
        "72085773905f49d67317d4c61dea75f0814005316993733cba75a4569c03f58b",
        "e815d5454d8868a1b71103d46aea651843ad97dcce11145d42a8abdabf84d367")


def references():
    protocol, samples = child_samples.acquisition("gcd_controls", PINS)
    path = "gcd_controls/evaluation-plan.json"
    plan = model.decode_report(registered(path, protocol["sources_sha256"]["experiments/" + path]))
    specs = {r["workload_id"]: r for r in protocol["cases"]}
    source = specs["gcd"]
    pairs, seed = map(int, verified(bytes.fromhex(source["stdin_hex"]), source["input_sha256"]).split())
    known = {r["binary_sha256"] for r in mixed_transfer.prior_rows()}
    rows = []
    for name in plan["groups"]["stream"] + plan["groups"]["loop"]:
        spec = specs[name]
        require(spec["binary_sha256"] not in known, "reused divide control ELF")
        verified(bytes.fromhex(spec["stdout_hex"]), spec["expected_sha256"])
        rows.append(dict(case=name, problem="gcd", panel="gcd_controls", solver=spec["archive_member"].split("/")[-2],
                         pairs=pairs, seed=seed, gce_samples_ns=samples[name],
                         archive_sha256=protocol["archives_sha256"][spec["binary_archive"]],
                         contrasts={key: b for key, (a, b) in plan["contrasts"].items() if a == name},
                         **{k: spec[k] for k in (*child_samples.HASHES, "binary_archive", "archive_member",
                                                "input_file", "input_size")}))
    require(model.fingerprint(rows) == REFERENCE, "different divide controls")
    return rows


def tables(pairs, state, stream_size):
    """Generate both fixtures in one Euclidean pass over the original xorshift32 input."""
    def operand():
        nonlocal state
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        return max(1, state & 0x7fffffff)

    record = Struct("<III")
    # Pack into one exact-size backing store shared by all three stream ELFs.
    stream = bytearray(stream_size)
    original, buckets = bytearray(), defaultdict(bytearray)
    offset = 0
    for _ in range(pairs):
        a, b = operand(), operand()
        dividend, divisor, previous, count = a, b, 0, 0
        while divisor:
            record.pack_into(stream, offset, dividend, divisor, previous)
            offset += record.size
            previous = dividend % divisor
            dividend, divisor = divisor, previous
            count += 1
        row = record.pack(a, b, count)
        original.extend(row)
        buckets[count].extend(row)
    require(offset == stream_size, "different Euclidean stream length")
    return {"stream.bin": memoryview(stream).toreadonly(), "loop_original.bin": bytes(original),
            "loop_grouped.bin": b"".join(buckets[k] for k in sorted(buckets))}


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different divide input registration")
    specs = {row["input_file"]: row for row in rows}
    stream = specs["stream.bin"]
    data = tables(stream["pairs"], stream["seed"], stream["input_size"])
    for name, spec in specs.items():
        require(len(data[name]) == spec["input_size"], "wrong divide input size")
        verified(data[name], spec["input_sha256"])
    for row, binary in child_samples.archived_programs(rows):
        yield row, binary, data[row["input_file"]]


def comparisons(rows, estimates):
    """Subtract median times and bound each difference with opposite sample endpoints."""
    def subtract(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[3], a[3] - b[2])

    by_case, values = {}, {}
    for row, ns in zip(rows, estimates, strict=True):
        samples = row["gce_samples_ns"]
        by_case[row["case"]] = row
        values[row["case"]] = median(samples), ns, min(samples), max(samples)
    differences = {}
    for name, left in by_case.items():
        for key, other in left["contrasts"].items():
            right = by_case[other]
            order = key.startswith("order_")
            require(left["expected_sha256"] == right["expected_sha256"]
                    and (left["binary_sha256"] == right["binary_sha256"]) == order
                    and (left["input_sha256"] == right["input_sha256"]) != order, "unmatched divide controls")
            differences[key] = subtract(values[name], values[other])
    differences["interaction"] = subtract(differences["order_remainder"], differences["order_counted"])
    return {key: dict(native_delta_ns=native, estimated_delta_ns=estimate, native_range_ns=[low, high])
            for key, (native, estimate, low, high) in differences.items()}
