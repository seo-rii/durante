"""Replay the component and pooled CPU clocks on the two cohorts that motivated the trial."""
import argparse
from collections import Counter, defaultdict
import gzip
import importlib.util
import json
from pathlib import Path

import prepare
from score import compare


HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / "anonymous_pages"
HOSTS = tuple(f"h{i}" for i in range(5)) + ("gce",)
STANDARD_REG = "e46dc861e5acdb815acfba8a87696d2c5731ff12022730be7b2df5b89fe669de"
PARENT_RESULTS = "b1bd80ffb47c82f74ee600262da1a55fdfc5c84d8c580ba72918795ee36884be"


def archive_json(raw, expected_sha):
    if prepare.digest(raw) != expected_sha:
        raise ValueError("historical registration or receipt digest differs from the published archive")
    return json.loads(raw)


def host_rows(read, host, catalog, receipts, sampled, verify_row):
    identity_raw = read(f"evidence/{host}/identity.json")
    identity = json.loads(identity_raw)
    journal = gzip.decompress(read(f"evidence/{host}/trials.jsonl.gz"))
    hashes = dict(identity_sha256=prepare.digest(identity_raw), journal_sha256=prepare.digest(journal))
    if any(hashes[k] != receipts[k] for k in hashes):
        raise ValueError(f"{host} identity or journal differs from the archived receipt")
    for key in ("guest_sha256", "panel_sha256", "trial_sha256", "runtime_sha256", "runtime_versions"):
        if identity[key] != catalog[key]:
            raise ValueError(f"{host} enrollment differs from the registration for {key}")
    if not identity["policy_supported"] or identity["affinity"] != [min(identity["available_affinity"])]:
        raise ValueError(f"{host} has no pinned, standardized measurements")
    if host == "gce" and identity["affinity"] != [1]:
        raise ValueError("historical reference CPU changed")
    registry = {r["case"]: r for r in catalog["control_cases"] + catalog["targets"]}
    if not sampled:
        # The original standard-clock guest authenticated executables, inputs and outputs.
        # It added the per-row source hash in the following sampled cohort.
        registry = {name: {key: value for key, value in case.items() if key != "source_sha256"}
                    for name, case in registry.items()}
    rows = [json.loads(line) for line in journal.splitlines()]
    order = catalog["orders"][host]
    if len(rows) != receipts["rows"] or len(order) != len(rows):
        raise ValueError(f"{host} is missing registered observations")
    selected = defaultdict(list)
    policy = "default" if host == "gce" else "off"
    for ordinal, (row, entry) in enumerate(zip(rows, order, strict=True), 1):
        key, _, mode = entry
        verify_row(row, identity, registry[key], entry, ordinal, sampled=sampled)
        if mode == policy:
            selected[key].append(row)
    names = {r["case"] for r in catalog["targets"]} if host == "gce" else set(registry)
    reps = range(7 if host == "gce" else 3)
    if any(Counter(row["rep"] for row in selected[name]) != Counter(reps) for name in names):
        raise ValueError(f"{host} has an incomplete repeat set")
    return selected, dict(rows=len(rows), **hashes), identity["instance_uuid"]


def history(aonohako):
    def standard(path):
        return prepare.previous.git_file(aonohako, prepare.previous.STANDARD_COMMIT,
                                         f"{prepare.previous.STANDARD_DIR}/{path}")

    def previous(path):
        return (PARENT / path).read_bytes()

    specification = importlib.util.spec_from_file_location("anonymous_clock", PARENT / "score.py")
    anonymous_clock = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(anonymous_clock)
    standard_reg = archive_json(standard("registration.json"), STANDARD_REG)
    parent_reg = archive_json(previous("registration.json"), prepare.PARENT_REG)
    parent_results = archive_json(previous("results.json"), PARENT_RESULTS)
    reg = json.loads((HERE / "registration.json").read_bytes())
    if reg["reference_components"] != prepare.reference(aonohako, reg):
        raise ValueError("component references differ from the original 24 seven-run GCE controls")
    if reg["page_price_ns"] != parent_reg["page_price_ns"] or reg["page_kib"] != parent_reg["page_kib"]:
        raise ValueError("historical comparison must use the registered page price and size")

    result = {}
    for label, commit, reread, catalog, sampled in (
        ("standard_clock", prepare.previous.STANDARD_COMMIT, standard, standard_reg, False),
        ("anonymous_pages", prepare.PARENT_COMMIT, previous, parent_reg, True),
    ):
        if catalog["control_cases"] != reg["control_cases"]:
            raise ValueError("the 24 transfer controls changed")
        groups, journals, identities = {}, {}, []
        for host in HOSTS:
            if sampled:
                receipt = parent_results["journals"][host]
            elif host == "gce":
                audit = json.loads(reread("evidence/gce/audit.json"))
                receipt = dict(rows=audit["rows"], journal_sha256=audit["trials_sha256"],
                               identity_sha256=audit["identity_sha256"])
            else:
                receipt = json.loads(reread(f"evidence/{host}/cloud.json"))
            groups[host], journals[host], identity = host_rows(
                reread, host, catalog, receipt, sampled, anonymous_clock.verify_row)
            identities.append(identity)
        if len(set(identities)) != len(HOSTS):
            raise ValueError("historical worker enrolled more than once")
        keys = [r["case"] for r in catalog["targets"]]
        result[label] = dict(commit=commit, journals=journals, **compare(reg, groups, target_keys=keys))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--aonohako", type=Path, required=True, help="local checkout containing the pinned standard-clock commit")
    cli.add_argument("--check", type=Path, help="compare against an existing history JSON file")
    args = cli.parse_args()
    output = history(args.aonohako)
    if args.check:
        if json.loads(args.check.read_bytes()) != output:
            raise SystemExit("historical replay differs")
    else:
        print(json.dumps(output, indent=2, sort_keys=True, allow_nan=False))
