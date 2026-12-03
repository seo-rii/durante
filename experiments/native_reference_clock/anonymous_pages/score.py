"""Replay the registered common-clock comparison from the six raw CPU journals."""
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import uuid


HERE = Path(__file__).resolve().parent
FREEZE = "aa2d5f28af217f0d576bf9ec4250d5fb81f4fc7b"
REGISTRATION_SHA256 = "4ffe51fe09f38622e8ae7867e870842907b80a4b8d17e7233c633c31a561d350"
SLOTS = tuple(f"h{i}" for i in range(5))
MODELS = ("scaled_cpu", "total_rss", "anonymous_rss")
IDENTITY_KEYS = ("guest_sha256", "standard_guest_sha256", "page_guest_sha256", "long_guest_sha256",
                 "managed_guest_sha256", "native_guest_sha256", "runtime_versions", "runtime_sha256",
                 "trial_sha256", "panel_sha256", "contest_manifest_sha256", "dreaming_manifest_sha256")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def digest(raw):
    return sha256(raw).hexdigest()


def natural(number):
    return type(number) is int and number >= 0


def prices(row, scale, price, page_kib):
    gross = scale * row["cpu_ns"]
    system = scale * row["system_ns"]

    def corrected(kib):
        if kib is None:
            return None
        pages = min(Fraction(kib, page_kib), row["minor_faults"])
        return gross - min(system, pages * price)

    return dict(scaled_cpu=gross, total_rss=corrected(row["peak_rss_kib"]),
                anonymous_rss=corrected(row["sampled_anon_rss_peak_kib"]))


def worker_scale(controls, groups, repeat_statistic=median):
    if not groups:
        return None
    return median(Fraction(reference, repeat_statistic([row["cpu_ns"] for row in groups[name]]))
                  for name, reference in controls.items())


def aggregate(values, statistic=median):
    return None if not values or None in values else statistic(values)


def second_of_five(values):
    require(len(values) == 5, "expected five worker summaries")
    return None if None in values else sorted(values)[1]


def clock_result(value, reference):
    if value is None or reference is None:
        return {"estimate_ns": None if value is None else round(value), "error_pct": None, "within_30pct": False}
    error = Fraction(value, reference) - 1
    return {"estimate_ns": round(value), "error_pct": float(error * 100), "within_30pct": abs(error) <= Fraction(3, 10)}


def verify_row(row, identity, meta, expected, ordinal, *, sampled=True):
    name, rep, policy = expected
    require(all(row[k] == v for k, v in identity.items()), "identity changed within journal")
    require((row["case"], row["rep"], row["policy"], row["request_key"], row["ordinal"]) ==
            (name, rep, policy, f"{policy}/{name}", ordinal), "wrong case, order or repeat")
    for key in ("stdout_sha256", "program_sha256", "input_sha256", "source_sha256"):
        if key in meta:
            require(row[key] == meta[key], f"mismatched {key} for {name}")
    runtime = meta.get("language") or meta["runtime"]
    require(row["executable_sha256"] == identity["runtime_sha256"][runtime], "changed runtime executable")
    require(type(row["returncode"]) is int and row["returncode"] == 0
            and all(natural(row[k]) for k in ("cpu_ns", "user_ns", "system_ns", "elapsed_ns",
                                               "peak_rss_kib", "minor_faults", "major_faults"))
            and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0 and row["elapsed_ns"] > 0,
            "invalid wait4 CPU or resource counters")
    require(row["effective_thp_disable"] == (1 if policy == "off" else identity["inherited_thp_disable"]),
            "incorrect page policy")
    if not sampled:
        fields = ("sample_count", "sampled_anon_rss_peak_kib", "sample_interval_ns", "sample_max_gap_ns")
        require(not any(k in row for k in fields), "unexpected process sampling in wait4-only journal")
        return
    if "language" in meta:
        return
    n, peak, gap = row["sample_count"], row["sampled_anon_rss_peak_kib"], row["sample_max_gap_ns"]
    require(natural(n) and row["sample_interval_ns"] == 1_000_000
            and ((n == 0 and peak is None and gap is None)
                 or (n > 0 and natural(peak) and peak % identity["page_size_kib"] == 0
                     and natural(gap) and 0 < gap <= row["elapsed_ns"])), "invalid anonymous RSS sample")


def host_journal(root, host, reg, cases, *, sampled=True, identity_keys=IDENTITY_KEYS):
    folder = root / host
    identity_bytes = (folder / "identity.json").read_bytes()
    identity = json.loads(identity_bytes)
    raw = gzip.decompress((folder / "trials.jsonl.gz").read_bytes())
    rows = [json.loads(line) for line in raw.splitlines()]
    for key in identity_keys:
        require(identity[key] == reg[key], f"wrong {host} {key}")
    require(str(uuid.UUID(identity["instance_uuid"])) == identity["instance_uuid"]
            and identity["accounting"] == "linux_wait4_child_user_plus_system_us"
            and identity["page_size_kib"] == reg["page_kib"] == 4
            and identity["inherited_nursery_env"] is None, f"wrong {host} identity or page size")
    supported = identity["policy_supported"]
    require(type(supported) is bool and (not supported or (identity["policy_error"] is None
            and identity["nursery_bytes"]["off"] == 4 * 1024**2
            and natural(identity["inherited_thp_disable"]) and identity["inherited_thp_disable"] in (0, 1, 3)
            and natural(identity["nursery_bytes"]["default"]) and identity["nursery_bytes"]["default"] > 0)),
            "inconsistent policy probe")
    order = reg["orders"][host] if supported else []
    require(len(rows) == len(order), f"incomplete {host} journal")
    groups = defaultdict(list)
    for ordinal, (row, entry) in enumerate(zip(rows, order, strict=True), 1):
        verify_row(row, identity, cases[entry[0]], entry, ordinal, sampled=sampled)
        groups[row["case"]].append(row)
    return identity, groups, {"rows": len(rows), "identity_sha256": digest(identity_bytes),
                              "journal_sha256": digest(raw)}


def verify_cloud(folder, index, reg, identity, journal, removed, freeze):
    meta = read(folder / "cloud.json")
    settings = dict(cpu="1", memory="2Gi", concurrency=1, cpu_idle=True,
                    gen2=True, max_instances=1, startup_cpu_boost=False)
    require(meta["slot"] == removed["slot"] == index and meta["absent_before"] is True
            and meta["settings"] == settings and meta["image"] == reg["image"]
            and meta["panel_sha256"] == reg["payload_sha256"]
            and meta["runtime_bundle_sha256"] == reg["runtime_bundle_sha256"]
            and meta["unauthenticated_status"] in (401, 403), "wrong Cloud Run enrollment")
    require(meta["freeze"] == freeze and all(meta[k] == v for k, v in journal.items())
            and meta["policy_supported"] == identity["policy_supported"],
            "Cloud Run audit does not bind the original journal")
    revision = f"projects/hancomac/locations/{reg['cloud_region']}/services/{identity['service']}/revisions/{identity['revision']}"
    require(meta["service"] == identity["service"] == removed["service"]
            and meta["uid"] == removed["service_uid"] and removed["revision"] == revision
            and meta["revisions"] == [{"name": revision, "uid": removed["revision_uid"]}]
            and removed["service_http"] == removed["revision_http"] == 404, "wrong service or revision cleanup")
    require(len(identity["affinity"]) == 1 and set(identity["affinity"]) <= set(identity["available_affinity"]),
            "unbound Cloud Run process")


def verify_reference(folder, reg, identity, journal, freeze, registration_sha):
    platform, boot, removed, audit = (read(folder / p) for p in ("platform.json", "boot-key.json", "cleanup.json", "audit.json"))
    second = read(folder / "independent-deletion.json")
    require(platform["source"] == audit["freeze"] == freeze
            and platform["registration_sha256"] == audit["registration_sha256"] == registration_sha
            and platform["oci_source_manifest_sha256"] == reg["image"].split("sha256:")[1], "changed GCE registration")
    require(platform["machine_type"] == "n2d-standard-4" and platform["cpu_platform"] == "AMD Milan"
            and platform["project"] == "hancomac" and platform["zone"] == "asia-northeast3-a" and platform["threads_per_core"] == 1
            and platform["boot_image"] == "debian-12-bookworm-v20261117" and platform["image_id"] == "2250282185721494505"
            and platform["disk_auto_delete"] is True and not platform["external_ip"] and not platform["service_account"]
            and boot["cpu1_thread_siblings"] == "1" and boot["boot_id"] == identity["revision"]
            and identity["affinity"] == identity["available_affinity"] == [1]
            and identity["cpu_model"] == boot["cpu_model"] == "AMD EPYC 7B13"
            and not identity["service"] and boot["page_size_bytes"] == 4096, "wrong reference CPU or boot")
    require(platform["name"] == boot["name"] == removed["name"] == second["name"]
            and platform["instance_id"] == removed["instance"] == boot["instance_id"] == second["instance_id"]
            and platform["disk_id"] == removed["disk"] == second["disk_id"]
            and removed["instance_http"] == removed["boot_disk_http"] == 404
            and second["results"] == audit["second_deletion_check"] == {"instances": 404, "disks": 404}
            and second["private_key_removed"] is True, "incorrect VM cleanup")
    require(audit["rows"] == journal["rows"] and audit["trials_sha256"] == journal["journal_sha256"]
            and audit["identity_sha256"] == journal["identity_sha256"], "wrong GCE journal digest")


def compare(reg, hosts, repeat_statistic=median):
    targets = [r["case"] for r in reg["targets"]]
    scales = {h: worker_scale(reg["reference_controls"], hosts[h], repeat_statistic) for h in SLOTS}
    price = Fraction(*reg["page_price_ns"])
    cases = {}
    for key in targets:
        reference_rows = hosts["gce"].get(key, [])
        reference = aggregate([r["cpu_ns"] for r in reference_rows])
        by_worker = {}
        missing = {}
        user_floors = []
        for host in SLOTS:
            rows = hosts[host].get(key, [])
            missing[host] = sum(r["sampled_anon_rss_peak_kib"] is None for r in rows)
            times = [prices(row, scales[host], price, reg["page_kib"]) for row in rows]
            by_worker[host] = {m: aggregate([r[m] for r in times], repeat_statistic) for m in MODELS}
            user_floors.append(aggregate([scales[host] * (r["cpu_ns"] - r["system_ns"]) for r in rows],
                                         repeat_statistic))
        missing["gce"] = sum(r["sampled_anon_rss_peak_kib"] is None for r in reference_rows)
        individual = {m: clock_result(second_of_five([by_worker[h][m] for h in SLOTS]), reference) for m in MODELS}
        if missing["gce"]:
            individual["anonymous_rss"]["within_30pct"] = False
        floor = second_of_five(user_floors)
        cases[key] = dict(reference_ns=reference, models=individual, missing_anon_samples=missing,
                          scaled_user_floor_ns=None if floor is None else [floor.numerator, floor.denominator],
                          floor_exceeds_upper_limit=(None if floor is None or reference is None
                                                     else floor > Fraction(13, 10) * reference),
                          worker_medians_ns={h: {m: round(v) if v is not None else None for m, v in t.items()}
                                             for h, t in by_worker.items()})
    summary = {}
    for label, keys in (("all", targets), ("regression", reg["previous_targets"]), ("transfer", reg["unseen_targets"])):
        summary[label] = {}
        for m in MODELS:
            scores = [(cases[k]["models"][m], k) for k in keys]
            valid = [(abs(row["error_pct"]), k) for row, k in scores if row["error_pct"] is not None]
            worst = max(valid, default=(None, None))
            summary[label][m] = dict(within_30pct=sum(row["within_30pct"] for row, _ in scores),
                                     complete=sum(row["error_pct"] is not None and (m != "anonymous_rss" or
                                                  not any(cases[k]["missing_anon_samples"].values())) for row, k in scores),
                                     available=len(valid), total=len(keys), worst_case=worst[1], worst_abs_pct=worst[0])
    complete = (all(hosts.values()) and all(not any(c["missing_anon_samples"].values()) for c in cases.values()))
    return dict(qualified=bool(complete and summary["all"]["anonymous_rss"]["within_30pct"] == len(targets)),
                scales={h: [v.numerator, v.denominator] if v is not None else None for h, v in scales.items()},
                page_price_ns=reg["page_price_ns"], cases=cases, summary=summary)


def replay():
    root = HERE / "evidence"
    reg = read(HERE / "registration.json")
    registration_sha = digest((HERE / "registration.json").read_bytes())
    freeze = read(root / "freeze.json")
    require(freeze["commit"] == FREEZE and freeze["registration_sha256"] == registration_sha == REGISTRATION_SHA256 and
            freeze["payload_sha256"] == reg["payload_sha256"] == digest((HERE / "workloads.tar.gz").read_bytes())
            and reg["guest_sha256"] == digest((HERE / "guest.py").read_bytes()), "wrong frozen payload")
    require(reg["primary_rank"] == 2 and reg["workers"] == 5 and reg["replacement_workers"] == 0
            and reg["page_price_ns"] == [13852773, 9344], "different model")
    controls = set(reg["controls"])
    targets = set(reg["previous_targets"]) | set(reg["unseen_targets"])
    registry = {r["case"]: r for r in reg["control_cases"] + reg["targets"]}
    require(len(controls) == len(targets) == 24 and len(reg["previous_targets"]) == 16 and len(reg["unseen_targets"]) == 8
            and len(registry) == 48 and not controls & targets and set(reg["reference_controls"]) == controls,
            "wrong target or control panel")
    removed = read(root / "cloud-deletion.json")
    require(len(removed) == 5, "wrong number of Cloud Run deletions")
    cloud_audit = read(root / "cloud-audit.json")
    require(cloud_audit["source"] == FREEZE and cloud_audit["registration_sha256"] == registration_sha,
            "wrong independent Cloud Run audit")
    for field in ("service", "service_uid", "revision", "revision_uid"):
        require(len({r[field] for r in removed if isinstance(r[field], str) and r[field]}) == 5,
                f"duplicate or empty Cloud Run {field}")
    hosts, journals, identities = {}, {}, []
    for host in (*SLOTS, "gce"):
        expected = ({(k, r, "default") for k in targets for r in range(7)} if host == "gce" else
                    {(k, r, "off") for k in controls | targets for r in range(3)})
        order = reg["orders"][host]
        require(set(map(tuple, order)) == expected and len(order) == len(expected)
                and (host == "gce" or all(k in controls for k, _, _ in order[:72])), f"wrong {host} schedule")
        identity, hosts[host], journals[host] = host_journal(root, host, reg, registry)
        identities.append(identity["instance_uuid"])
        if host == "gce":
            verify_reference(root / host, reg, identity, journals[host], freeze["commit"], registration_sha)
        else:
            n = SLOTS.index(host)
            verify_cloud(root / host, n, reg, identity, journals[host], removed[n], freeze["commit"])
            expected = dict(slot=n, service_uid=removed[n]["service_uid"], **journals[host])
            require(cloud_audit["receipts"][n] == expected, "independent Cloud Run audit disagrees")
    require(len(set(identities)) == 6, "duplicate worker enrollment")
    result = compare(reg, hosts)
    cloud_missing = sum(case["missing_anon_samples"][h] for case in result["cases"].values() for h in SLOTS)
    require(cloud_audit["missing_target_samples"] == cloud_missing
            and cloud_audit["qualified_slots"] == sum(journals[h]["rows"] == 144 for h in SLOTS)
            and cloud_audit["observed_rows"] == sum(journals[h]["rows"] for h in SLOTS), "incorrect Cloud Run totals")
    # Secondary retrospective sensitivity. The GCE reference and all enrolled
    # rows stay fixed. The same rule applies to controls and targets on a worker.
    fastest = compare(reg, hosts, repeat_statistic=min)
    sensitivity = dict(scales=fastest["scales"], summary=fastest["summary"],
                       anonymous_errors_pct={k: v["models"]["anonymous_rss"]["error_pct"]
                                             for k, v in fastest["cases"].items()})
    return dict(freeze=freeze["commit"], registration_sha256=registration_sha, journals=journals,
                fastest_repeat_sensitivity=sensitivity, **result)


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
