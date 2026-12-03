"""Price resident pages from a paired calibration and replay the frozen five-worker clock."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
ARCHIVE_COMMIT = "f64dbb899f90eab07fa1cd0922a95020b02d63be"
ARCHIVE_PATH = "docs/durante/cloud-run-standard-clock"
CALIBRATION_FREEZE = "52ceadc9b348a7b7cc25a6cc6c6432cc337f728e"
REGISTRATION_SHA256 = "393bbc7c1833ad1ba3adcac9631de1c95531cf6ecb69b27b0065934e4f88a4d1"
CLOUD = tuple(f"h{i}" for i in range(5))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonnegative(value):
    return type(value) is int and value >= 0


def ratio(value):
    return [value.numerator, value.denominator]


def lines(raw):
    return [json.loads(line) for line in raw.splitlines()]


def calibration_price(rows):
    """A malformed receipt is distinct from a valid observation of partial THP allocation."""
    schedule = [(rep, mode) for rep in range(1, 8) for mode in ("nohuge", "huge")]
    require([(r["rep"], r["mode"]) for r in rows] == schedule, "wrong seven-pair schedule")
    pairs = []
    prices = []
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        reasons = []
        for row in (a, b):
            if row["exit"] != 0:
                reasons.append(f"{row['mode']}: process exit {row['exit']}")
                continue
            before, after = row["before"], row["after"]
            fields = ("major_faults", "minor_faults", "user_us", "system_us")
            require(all(nonnegative(before[f]) and nonnegative(after[f]) and after[f] >= before[f]
                        for f in fields), "invalid getrusage totals")
            for f in ("major_faults", "minor_faults"):
                require(nonnegative(row[f]) and row[f] == after[f] - before[f], f"inconsistent {f}")
            require(nonnegative(row["before_cpu_ns"]) and nonnegative(row["after_cpu_ns"])
                    and nonnegative(row["cpu_ns"]) and row["cpu_ns"] > 0
                    and row["cpu_ns"] == row["after_cpu_ns"] - row["before_cpu_ns"], "inconsistent CPU interval")
            if (row["cpu"], row["address_mod_2m"], row["bytes"], row["touched_pages"], row["checksum"]) != (
                    1, 0, 256 * 1024**2, 65536, 4227072):
                reasons.append(f"{row['mode']}: wrong CPU, mapping or checksum")
            huge = row["anon_huge_kb"]
            # touch.c reports -1 when it cannot identify the exact VMA in smaps.
            require(type(huge) is int and -1 <= huge <= 262144, "invalid observed huge-page size")
            if huge == -1:
                reasons.append(f"{row['mode']}: exact mapping absent from smaps")
            elif huge != (0 if row["mode"] == "nohuge" else 262144):
                reasons.append(f"{row['mode']}: observed {huge} KiB of huge pages")
            if row["major_faults"]:
                reasons.append(f"{row['mode']}: major page fault")
        pair = {"rep": a["rep"], "reasons": reasons}
        if not reasons:
            avoided = a["minor_faults"] - b["minor_faults"]
            if avoided > 0:
                cpu_delta = a["cpu_ns"] - b["cpu_ns"]
                price = Fraction(cpu_delta, avoided)
                prices.append(price)
                pair.update(cpu_delta_ns=cpu_delta, avoided_minor_faults=avoided, price_ns=ratio(price))
            else:
                reasons.append("no positive reduction in minor faults")
        pairs.append(pair)
    measured = median(prices) if prices else None
    why = None
    if len(prices) < 4:
        why = "fewer than four qualified pairs"
    elif measured <= 0:
        why = "nonpositive median price"
    return (None if why else measured), {
        "qualified_pairs": len(prices), "pairs": pairs, "unavailable_reason": why,
        "median_ns_per_avoided_fault": None if measured is None else ratio(measured),
    }


def verify_gce(folder, registration, identity, report):
    def read(name):
        return json.loads((folder / name).read_bytes())

    platform, removed = read("platform.json"), read("cleanup.json")
    audit, boot = read("audit.json"), read("boot-key.json")
    settings = registration["gce"]
    actual_hash = sha256((HERE / "registration.json").read_bytes()).hexdigest()
    require(platform["source"] == audit["registered_commit"] == CALIBRATION_FREEZE
            and platform["registration_sha256"] == audit["registration_sha256"] == actual_hash == REGISTRATION_SHA256,
            "calibration does not match the public freeze")
    for field in ("project", "zone", "cpu_platform", "machine_type", "threads_per_core", "boot_image",
                  "external_ip", "service_account"):
        require(platform[field] == settings[field], f"different GCE {field}")
    require(identity["cpu1"] == settings["model"] and boot["cpu1_thread_siblings"] == identity["cpu1_thread_siblings"] == "1"
            and platform["image_id"] == settings["boot_image_id"] and platform["disk_auto_delete"] is True,
            "reference CPU or boot image differs")
    require(platform["name"] == removed["name"]
            and platform["instance_id"] == removed["instance"] == audit["instance_id"] == boot["instance_id"]
            and platform["disk_id"] == removed["disk"] and audit["boot_id"] == boot["boot_id"]
            and removed["instance_http"] == removed["boot_disk_http"] == 404
            and audit["cleanup_http"] == {"disks": 404, "instances": 404}, "mismatched GCE boot or cleanup")
    # The independent measurement audit retains the signed median. The candidate
    # separately requires a positive median before applying any discount.
    audited_price = report["median_ns_per_avoided_fault"] if report["qualified_pairs"] >= 4 else None
    require(audit["raw_sha256"] == report["raw_sha256"] and audit["raw_rows"] == 14
            and audit["required_pairs"] == 4 and audit["qualified_pairs"] == report["qualified_pairs"]
            and audit["price_ns_per_avoided_fault"] == audited_price, "GCE audit differs from measured rows")


def read_calibration(folder, registration, is_gce):
    spec = registration["calibration"]
    kit = HERE / "calibration-kit.tar.gz"
    require(sha256(kit.read_bytes()).hexdigest() == spec["kit_sha256"]
            and sha256((HERE / "touch.c").read_bytes()).hexdigest() == spec["source_sha256"]
            and sha256((HERE / "calibration.json").read_bytes()).hexdigest() == spec["protocol_sha256"],
            "different calibration kit or protocol")
    with tarfile.open(kit) as archive:
        require(set(archive.getnames()) == {"run.py", "touch"}, "unexpected calibration kit")
        for name, digest in (("run.py", "driver_sha256"), ("touch", "binary_sha256")):
            require(sha256(archive.extractfile(name).read()).hexdigest() == spec[digest], f"different {name}")
    raw = (folder / "raw.jsonl").read_bytes()
    identity = json.loads((folder / "identity.json").read_bytes())
    require(spec["min_qualified_pairs"] == 4, "wrong qualification threshold")
    require(identity["code_sha256"] == spec["source_sha256"]
            and identity["binary_sha256"] == spec["binary_sha256"]
            and identity["registration_sha256"] == spec["protocol_sha256"]
            and int(identity["pmd_size"]) == 2097152, "different calibration executable, protocol or page size")
    price, report = calibration_price(lines(raw))
    report.update(cpu=identity["cpu1"], raw_sha256=sha256(raw).hexdigest())
    if is_gce:
        verify_gce(folder, registration, identity, report)
    return price, report


def read_archive(repo, spec):
    require(spec["commit"] == ARCHIVE_COMMIT and spec["directory"] == ARCHIVE_PATH, "different Aonohako study")
    paths = {"registration.json"} | {f"evidence/{h}/trials.jsonl.gz" for h in ("gce", *CLOUD)}
    require(set(spec["sha256"]) == paths, "unexpected archive manifest")

    def get(path):
        obj = f"{ARCHIVE_COMMIT}:{ARCHIVE_PATH}/{path}"
        raw = subprocess.check_output(["git", "-C", str(repo), "show", obj])
        require(sha256(raw).hexdigest() == spec["sha256"][path], f"archive digest differs for {path}")
        return raw

    study = json.loads(get("registration.json"))
    controls = study["controls"]
    targets = [case["case"] for case in study["targets"]]
    cases = {c["case"]: c for c in study["control_cases"] + study["targets"]}
    require(len(set(controls)) == len(controls) == 24 and len(set(targets)) == len(targets) == 16
            and len(cases) == 40 and set(cases) == set(controls + targets), "different controls or held-outs")
    data = {}
    instances = set()
    for host in ("gce", *CLOUD):
        rows = lines(gzip.decompress(get(f"evidence/{host}/trials.jsonl.gz")))
        groups = defaultdict(list)
        workers = set()
        for index, (row, scheduled) in enumerate(zip(rows, study["orders"][host], strict=True), 1):
            key, rep, policy = scheduled
            case = cases[key]
            require(row["ordinal"] == index and [row["case"], row["rep"], row["policy"]] == scheduled
                    and policy in ("default", "off") and row["request_key"] == f"{policy}/{key}", "invalid execution schedule")
            runtime = case.get("language") or case["runtime"]
            require(row["returncode"] == 0 and row["runtime_sha256"] == study["runtime_sha256"]
                    and row["executable_sha256"] == study["runtime_sha256"][runtime]
                    and all(row[f] == case[f] for f in ("program_sha256", "input_sha256", "stdout_sha256")),
                    "program, input, runtime or answer differs")
            require(row["accounting"] == "linux_wait4_child_user_plus_system_us"
                    and all(nonnegative(row[f]) for f in ("cpu_ns", "user_ns", "system_ns", "minor_faults", "peak_rss_kib"))
                    and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0, "invalid archived CPU or memory accounting")
            require(row["policy_supported"] is True and row["policy_error"] is None
                    and row["effective_thp_disable"] == int(policy == "off")
                    and row["nursery_bytes"]["off"] == 4194304, "different runtime settings")
            expected_cpu = 1 if host == "gce" else min(row["available_affinity"])
            require(row["affinity"] == [expected_cpu] and (host != "gce" or row["cpu_model"] == "AMD EPYC 7B13"),
                    "different reference or worker affinity")
            workers.add(row["instance_uuid"])
            groups[policy, key].append(row)
        repetitions = 7 if host == "gce" else 3
        require(len(groups) == 2 * len(cases) and all(sorted(r["rep"] for r in group) == list(range(repetitions))
                for group in groups.values()), "incomplete measurements")
        require(len(workers) == 1 and not instances.intersection(workers), "replaced or repeated worker")
        instances.update(workers)
        data[host] = groups
    return controls, targets, data


def charged(row, scale, price):
    pages = min(row["minor_faults"], Fraction(row["peak_rss_kib"], 4))
    discount = min(scale * row["system_ns"], price * pages)
    return scale * row["cpu_ns"] - discount


def compare(estimates, reference_ns):
    estimate = sorted(estimates)[1]
    error = Fraction(estimate, reference_ns) - 1
    return {"estimate_ns": ratio(estimate), "relative_error": ratio(error), "within_30": abs(error) <= Fraction(3, 10)}


def score(archive, price):
    controls, targets, data = archive
    ref = data["gce"]

    def cpu_median(group):
        return median(row["cpu_ns"] for row in group)

    scales = {h: median(Fraction(cpu_median(ref["off", k]), cpu_median(data[h]["off", k]))
                        for k in controls) for h in CLOUD}
    cases = {}
    for key in targets:
        gold = cpu_median(ref["default", key])
        baseline, candidate = [], []
        for host, scale in scales.items():
            runs = data[host]["off", key]
            baseline.append(scale * cpu_median(runs))
            if price is not None:
                candidate.append(median(charged(r, scale, price) for r in runs))
        cases[key] = {"reference_ns": gold, "baseline": compare(baseline, gold),
                      "candidate": compare(candidate, gold) if candidate else None}

    def coverage(method):
        worst = max(cases, key=lambda k: abs(Fraction(*cases[k][method]["relative_error"])))
        return {"within_30": sum(r[method]["within_30"] for r in cases.values()), "cases": len(cases),
                "worst_case": worst, "worst_relative_error": cases[worst][method]["relative_error"]}

    return {"worker_scales": {h: ratio(s) for h, s in scales.items()}, "cases": cases,
            "baseline": coverage("baseline"), "candidate": coverage("candidate") if price is not None else None}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--aonohako-repo", type=Path, required=True)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence/gce",
                     help="GCE reference or a local diagnostic calibration folder")
    cli.add_argument("--check", type=Path, help="require identical exported results")
    args = cli.parse_args()
    reg = json.loads((HERE / "registration.json").read_bytes())
    folder = args.evidence
    is_local = folder.resolve().name in ("local-old", "local-fresh")
    price, report = read_calibration(folder, reg, not is_local)
    result = {"measurement": "local diagnostic" if is_local else "pinned GCE",
              "calibration": report, **score(read_archive(args.aonohako_repo, reg["archive"]), price)}
    raw = json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.check:
        require(raw == args.check.read_text(), "result differs from the exported replay")
    else:
        print(raw, end="")


if __name__ == "__main__":
    main()
