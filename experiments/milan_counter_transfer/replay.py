"""Recompute every paired count and descriptive timing from the registered Milan run."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
import tarfile

from guest import schedule
from prepare import HERE, require, sha

FREEZE = "c606fa97b3e85da3b1373d3ea7d684e895677cfa"
REGISTRATION = "c8ac6ec52835e165e4ceec824fa9642ce276f67061b42058b384ec4ec29f4721"
COUNTERS = ("instructions", "rep_bytes", "rep_entries")


def read(path):
    return json.loads(path.read_bytes())


def raw(path):
    with tarfile.open(path) as archive:
        files = {m.name for m in archive if m.isfile()}
        require(files == {"output/platform.json", "output/trials.jsonl"}, "unexpected guest files")
        return (json.load(archive.extractfile("output/platform.json")),
                list(map(json.loads, archive.extractfile("output/trials.jsonl"))))


def counters(report, mode, profile):
    m = report["measurement"]
    e = report["execution"]
    require(e["state"] == "complete" and e["exit_code"] == 0 and e["cleanup_complete"] is True
            and m["valid"] is True and m["complete"] is True and m["quality"] == "uninterrupted",
            "failed or incomplete ordinary measurement")
    require(m["metric"] == "bb_entry_app_instructions" and m["scope"] == "process_tree_user_code" and
            m["rep_bytes_enabled"] is True and m["rep_telemetry_status"] == "movs_stos_only",
            "different work metric, scope or REP telemetry")
    require(report["cpuid_profile"] == m["cpuid_profile"] == profile, "wrong virtual CPU profile")
    result = {k: m[k] for k in COUNTERS}
    if mode == "latency":
        bound = m["latency_bound"]
        require(bound["version"] == report["latency_bound_version"] == 1, "different latency model")
        result["cycles_x16"] = bound["cycles_x16"]
    else:
        require(m.get("latency_bound") is None and report.get("latency_bound_version") is None,
                "unexpected latency measurement")
    require(all(type(v) is int and 0 <= v < 2**64 for v in result.values()), "invalid counter")
    return result


def summarize(rows, proto, cases):
    groups = defaultdict(lambda: defaultdict(list))
    native = 0
    require(len(rows) == len(list(schedule(proto))), "incomplete observation matrix")
    for spec, row in zip(schedule(proto), rows, strict=True):
        rep, target, size, mode, arm = spec
        require(spec == tuple(row[k] for k in ("rep", "target", "size", "mode", "arm")), "unexpected run order")
        require(row["exit"] == 0 and row["stdout_sha256"] == cases[target][size]["stdout_sha256"],
                "different output or exit")
        require(all(type(row[k]) is int and row[k] > 0 for k in ("elapsed_ns", "child_cpu_ns")), "missing timing")
        if arm == "native":
            require("report" not in row, "instrumented native control")
            native += 1
            continue
        counts = counters(row["report"], mode, proto["platform"]["cpuid"])
        groups[target, size, mode][arm].append((counts, row["child_cpu_ns"], row["elapsed_ns"]))

    table = []
    total_pairs = exact_work = exact_all = 0
    for (target, size, mode), arms in groups.items():
        base, candidate = arms["base"], arms["candidate"]
        require(len(base) == len(candidate) == proto["repetitions"], "missing paired observation")
        pairs = list(zip(base, candidate, strict=True))
        total_pairs += len(pairs)
        exact_work += sum(all(a[0][key] == b[0][key] for key in COUNTERS) for a, b in pairs)
        exact_all += sum(a[0] == b[0] for a, b in pairs)
        fields = {}
        for key in base[0][0]:
            before = [a[0][key] for a in base]
            after = [b[0][key] for b in candidate]
            delta = [b - a for a, b in zip(before, after, strict=True)]
            ppm = [abs(d) / a * 1_000_000 if a else None for d, a in zip(delta, before, strict=True)]
            fields[key] = dict(base=before, candidate=after, candidate_minus_base=delta,
                               exact_pairs=delta.count(0), max_absolute_difference=max(map(abs, delta)),
                               max_absolute_ppm=None if None in ppm else round(max(ppm), 6))
        times = {name: {"child_cpu_ns_median": median(r[1] for r in observations),
                        "elapsed_ns_median": median(r[2] for r in observations)}
                 for name, observations in arms.items()}
        table.append(dict(target=target, size=size, mode=mode, fields=fields, times=times))
    return dict(native_controls=native, pairs=total_pairs, exact_work_pairs=exact_work,
                exact_all_fields_pairs=exact_all, exact_parity=(exact_all == total_pairs), cells=table)


def replay(payload=None):
    reg = read(HERE / "registration.json")
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION, "different frozen registration")
    for name in ("guest.py", "protocol.json"):
        require(sha((HERE / name).read_bytes()) == reg["members"][name], "different registered source: " + name)
    if payload:
        require(sha(payload.read_bytes()) == reg["payload_sha256"], "different guest payload")
        with tarfile.open(payload) as archive:
            members = archive.getmembers()
            require([m.name for m in members] == sorted(reg["members"]), "different payload members")
            for member in members:
                require(member.isfile() and sha(archive.extractfile(member).read()) == reg["members"][member.name],
                        "different registered file")
    protocol = read(HERE / "protocol.json")
    proof = read(HERE / "evidence/guest.json")
    archive = HERE / "evidence/primary.tar.gz"
    require(proof["registration_commit"] == FREEZE and proof["payload_sha256"] == reg["payload_sha256"]
            and proof["raw_sha256"] == sha(archive.read_bytes()) and proof["exit"] == 0, "different trial or raw bytes")
    host, rows = raw(archive)
    require(proof["boot_sha256"] == host["boot_sha256"] and host["affinity"] == [1] and host["siblings"] == "1"
            and int(host["aslr_test"], 16) & 0x40000 and host["path"] == protocol["platform"]["path"]
            and host["stack_limits"] == [-1, -1], "wrong guest placement, stack or address policy")
    require(proof["platform"]["cpu_platform"] == protocol["platform"]["cpu"] and
            proof["platform"]["image"] == protocol["platform"]["image"] and
            proof["platform"]["machine_type"] == protocol["platform"]["machine"] and
            proof["platform"]["threads_per_core"] == 1 and proof["cleanup"] == {
                "instance_http": 404, "boot_disk_http": 404, "key_removed": True}, "wrong VM or incomplete cleanup")
    return summarize(rows, protocol, reg["cases"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published comparison differs from raw evidence")
        print(f"Verified {result['pairs']} instrumented pairs and {result['native_controls']} native controls.")
    else:
        print(json.dumps(result, indent=2))
