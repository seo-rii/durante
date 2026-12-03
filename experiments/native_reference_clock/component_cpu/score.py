"""Replay one pinned reference clock with separate measured user and kernel CPU scales."""
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("anonymous_score", HERE.parent / "anonymous_pages/score.py")
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
FREEZE = "cb1d0341996cafd44bc88532eb035d5345cb9acf"
REGISTRATION_SHA256 = "de002a11698ceecec269fb8714e2fdc92dd4c8d78faad027ce2a2c6c1b3475ab"
SLOTS = prior.SLOTS
MODELS = ("scaled_cpu", "shared_total_rss", "component_total_rss")
COMPONENTS = ("cpu_ns", "user_ns", "system_ns")
require = prior.require
read = prior.read
digest = prior.digest


def scales(reference, groups):
    result = {}
    for field in COMPONENTS:
        ratios = []
        for key, values in reference.items():
            rows = groups.get(key, [])
            observed = prior.aggregate([r[field] for r in rows])
            if observed is None or observed <= 0 or values[field] <= 0:
                break
            ratios.append(Fraction(values[field], observed))
        result[field] = median(ratios) if ratios and len(ratios) == len(reference) else None
    return result


def estimates(row, factors, price, page_kib):
    shared, user, system = (factors[k] for k in COMPONENTS)
    credit = price * min(row["minor_faults"], Fraction(row["peak_rss_kib"], page_kib))
    base = shared * row["cpu_ns"] if shared is not None else None
    return dict(scaled_cpu=base,
                shared_total_rss=None if shared is None else base - min(shared * row["system_ns"], credit),
                component_total_rss=None if user is None or system is None else
                user * row["user_ns"] + max(0, system * row["system_ns"] - credit))


def compare(reg, hosts, target_keys=None):
    keys = target_keys if target_keys is not None else [t["case"] for t in reg["targets"]]
    factors = {h: scales(reg["reference_components"], hosts[h]) for h in SLOTS}
    price = Fraction(*reg["page_price_ns"])
    cases = {}
    for key in keys:
        reference = prior.aggregate([r["cpu_ns"] for r in hosts["gce"].get(key, [])])
        workers = {}
        for h in SLOTS:
            values = [estimates(r, factors[h], price, reg["page_kib"]) for r in hosts[h].get(key, [])]
            workers[h] = {m: prior.aggregate([r[m] for r in values]) for m in MODELS}
        models = {m: prior.clock_result(prior.second_of_five([workers[h][m] for h in SLOTS]), reference) for m in MODELS}
        cases[key] = dict(reference_ns=reference, models=models,
                          worker_medians_ns={h: {m: round(v) if v is not None else None for m, v in values.items()}
                                             for h, values in workers.items()})
    summary = {}
    for label, group in (("all", keys), ("regression", reg["previous_targets"]), ("transfer", reg["unseen_targets"])):
        selected = [k for k in group if k in cases]
        summary[label] = {}
        for model in MODELS:
            scored = [(cases[k]["models"][model], k) for k in selected]
            numeric = [(abs(v["error_pct"]), k) for v, k in scored if v["error_pct"] is not None]
            magnitude, worst = max(numeric, default=(None, None))
            summary[label][model] = dict(within_30pct=sum(v["within_30pct"] for v, _ in scored), available=len(numeric),
                                         total=len(selected), worst_case=worst, worst_abs_pct=magnitude)
    qualified = bool(keys) and summary["all"]["component_total_rss"]["within_30pct"] == len(keys)
    return dict(qualified=qualified, page_price_ns=reg["page_price_ns"], cases=cases, summary=summary,
                scales={h: {k: [v.numerator, v.denominator] if v is not None else None for k, v in s.items()}
                        for h, s in factors.items()})


def replay():
    root = HERE / "evidence"
    reg = read(HERE / "registration.json")
    freeze = read(root / "freeze.json")
    require(freeze["commit"] == FREEZE and freeze["registration_sha256"] == REGISTRATION_SHA256
            and REGISTRATION_SHA256 == digest((HERE / "registration.json").read_bytes())
            and freeze["payload_sha256"] == reg["payload_sha256"] == digest((HERE / "workloads.tar.gz").read_bytes())
            and reg["guest_sha256"] == digest((HERE / "guest.py").read_bytes())
            and reg["parent_commit"] == "af38fcf797fee55e047638b0fdcfeb13f5e5a06d"
            and reg["page_price_ns"] == [13852773, 9344] and reg["page_kib"] == 4, "wrong frozen inputs")
    cases = {r["case"]: r for r in reg["targets"] + reg["control_cases"]}
    controls = set(reg["controls"])
    targets = {v["case"] for v in reg["targets"]}
    require(len(controls) == 24 and len(targets) == 32 and len(cases) == 56
            and len(reg["previous_targets"]) == 24 and len(reg["unseen_targets"]) == 8
            and set(reg["previous_targets"]) | set(reg["unseen_targets"]) == targets
            and set(reg["reference_components"]) == controls and reg["workers"] == 5
            and reg["replacement_workers"] == 0 and reg["primary_rank"] == 2, "wrong experiment design")
    require(all(set(v) == set(COMPONENTS) and all(prior.natural(n) and n > 0 for n in v.values())
                and v["cpu_ns"] == reg["reference_controls"][k] for k, v in reg["reference_components"].items()),
            "invalid frozen control CPU components")
    removed = read(root / "cloud-deletion.json")
    audit = read(root / "cloud-audit.json")
    require(audit["source"] == freeze["commit"] and audit["registration_sha256"] == freeze["registration_sha256"]
            and len(removed) == len(audit["receipts"]) == 5, "wrong Cloud Run audit")
    for field in ("service", "service_uid", "revision", "revision_uid"):
        require(len({r[field] for r in removed if isinstance(r[field], str) and r[field]}) == 5,
                f"duplicate or empty Cloud Run {field}")
    hosts, journals, identities, flags = {}, {}, [], {}
    for host in (*SLOTS, "gce"):
        order = reg["orders"][host]
        expected = ({(k, rep, "default") for k in targets for rep in range(7)} if host == "gce" else
                    {(k, rep, "off") for k in controls | targets for rep in range(3)})
        require(len(order) == len(expected) and set(map(tuple, order)) == expected and
                (host == "gce" or all(k in controls for k, _, _ in order[:72])), "wrong registered order")
        identity, hosts[host], journals[host] = prior.host_journal(
            root, host, reg, cases, sampled=False, identity_keys=(*prior.IDENTITY_KEYS, "anonymous_guest_sha256"))
        identities.append(identity["instance_uuid"])
        flags[host] = identity["hotspot_heap_flags"]
        if host == "gce":
            prior.verify_reference(root / host, reg, identity, journals[host], freeze["commit"], freeze["registration_sha256"])
        else:
            n = SLOTS.index(host)
            prior.verify_cloud(root / host, n, reg, identity, journals[host], removed[n], freeze["commit"])
            require(audit["receipts"][n] == dict(slot=n, service_uid=removed[n]["service_uid"], **journals[host]),
                    "Cloud Run independent journal mismatch")
    require(len(set(identities)) == 6 and audit["observed_rows"] == sum(journals[h]["rows"] for h in SLOTS)
            and audit["qualified_slots"] == sum(journals[h]["rows"] == 168 for h in SLOTS), "wrong enrolled workers")
    return dict(freeze=freeze["commit"], registration_sha256=freeze["registration_sha256"], journals=journals,
                hotspot_heap_flags=flags, **compare(reg, hosts))


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
