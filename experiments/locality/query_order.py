"""Independent replay of query permutations and Rust search footprints on Milan."""
from array import array
from statistics import median
import struct

from . import child_samples, default_model as model, peer
from .archive_panel import verified
from collect import require

ARCHIVE = model.HERE / "query-order.json.gz"
REFERENCE = "542c0e4a112640d7d21e2e2a8d7fe1f4caa936e1add5828b7ed6c37cddf4b7a0"
# Registered platform, compressed timing journal and per-child receipts.
STUDIES = {
    "search_order": (
        "gce-search-order",
        "e3b6ff2d00a2387354c747c3f9921a1d06b68910278ead42259ee99b867ca33c",
        "f5b31b004283b96b01af841acbc3d8983dd8380a458ed8f9c9b75609b47de986",
        "b6ec6d77e4dd086445478da6f25d6e8049327340875aaac642a19f0ef7afb84f",
    ),
    "search_footprint": (
        "gce-search-footprint",
        "627067573e52f676f977f63e0f6fd4022eb0a909a7a305de1cde16a9961e6a30",
        "0a11ed699ca8417d264acfb24aab3e2c895563a30a53cfc9df71db55d3efbfb6",
        "743de3c6571910c5b09e1d9a04f03e6c484c8ee71090761fc6e7d5c3ec82c03f",
    ),
}


def references():
    rows = []
    for study, pins in STUDIES.items():
        plan, times = child_samples.acquisition(study, pins)
        cases = plan["cases"]
        for spec in cases:
            name = spec["workload_id"]
            # The original Rust request appears in independent105. Both
            # search studies repeat it, and the second repeats rust_new.
            if name in ("rust_original", "rust_new", "archived"):
                continue
            solver = "rust" if study == "search_footprint" else name.split("_")[0]
            oracle = spec["oracle"]
            rows.append(dict(case=name, solver=solver, problem="lower_bound", panel=study,
                             archive_sha256=plan["archives_sha256"][spec["binary_archive"]], gce_samples_ns=times[name],
                             **{k: spec[k] for k in (*child_samples.HASHES, "binary_archive", "archive_member")},
                             **{k: oracle[k] for k in ("keys", "queries", "seed", "order")}))
    return rows


def query_input(row):
    keys, n, state = (row[k] for k in ("keys", "queries", "seed"))
    if row["solver"] == "rust":
        return f"{keys} {n} {state}\n".encode()
    # Regenerate the binary stdin from search_order/fixtures.py. The
    # search table is identical across permutations, and the SHA-256
    # check in revision.measure binds the exact little-endian byte order.
    targets = []
    for _ in range(n):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        targets.append(state % (2 * keys + 1))
    if row["order"] == "sorted":
        targets.sort()
    elif row["order"] == "block32":
        for index in range(0, n, 32):
            targets[index:index + 32] = sorted(targets[index:index + 32])
    return struct.pack("<QQ", keys, n) + array("I", targets).tobytes()


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different search registration")
    streams = {}
    for row, binary in child_samples.archived_programs(rows):
        key = row["input_sha256"]
        if key not in streams:
            streams[key] = verified(query_input(row), key)
        yield row, binary, streams[key]


def comparisons(rows, estimates):
    table = {r["case"]: (r, n) for r, n in zip(rows, estimates, strict=True)}
    result = {}
    for solver in ("cmov", "jcc"):
        group = [table[solver + "_" + order] for order in ("random", "block32", "sorted")]
        require(len({(row["binary_sha256"], row["expected_sha256"]) for row, _ in group}) == 1,
                "different search or checksum")
        native = [median(row["gce_samples_ns"]) for row, _ in group]
        predicted = [ns for _, ns in group]
        result[solver] = dict(native_ns=native, estimated_ns=predicted,
                              native_random_over_sorted=round(native[0] / native[-1], 4),
                              estimated_random_over_sorted=round(predicted[0] / predicted[-1], 4))
    rust = [(row, ns) for row, ns in zip(rows, estimates, strict=True) if row["solver"] == "rust"]
    result["rust"] = peer.compare(*zip(*rust, strict=True))
    return result
