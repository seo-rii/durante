"""Eleven archived Rust division inputs with standalone Milan wait4 timings.

The history round repeated two earlier inputs. Keep their first acquisition
only. Four new seeds use the GCD executable from the independent Rust panel.
"""
from collections import defaultdict

from . import child_samples, default_model as model, mixed_transfer
from .archive_panel import verified
from collect import require

ARCHIVE = model.HERE / "division.json.gz"
REFERENCE = "e4098df24633a3c9fb19e1f57dbc380544ad694cb2254d8a56c918c8e3a97a88"
# The platform binds the protocol, placement and decompressed dataset. Pin
# the compressed bytes and raw per-child receipts alongside it.
STUDIES = {
    "gcd_holdout": ("gce-gcd-controls/holdout",
                    "1563b66bc70cc73d4dd9925b97e5e6841587ee2a2bddb9c3ee6ff7f2a786a8c8",
                    "b8053c982769f2b82cc4303850b6423bfac3e50ce8342b20136bb4689ddb97e5",
                    "337b3cf1a34cd133cc82c647db36dc5ee9baccbe5bf06ef85828c4ec62264736"),
    "gcd_history": ("gce-gcd-history",
                    "c39aace29228b151f2a6116cb712270fb1acb5f48b23e113ba61d0cb19a14e0b",
                    "781dee80812c2845bfa20745539fe46423abe87d4ef19ef2bc0d595d56a49b79",
                    "df24469be1789b79ff6069c620a97f830ac20c6aeee92ae1231500b30ca4c5ab"),
    "divide_clock/fresh": ("divide-clock/fresh",
                           "61e03b51fc0a78144d145d1f72177140e8a1baa832b7d6fb36d6c7d8cb6ad02a",
                           "ea4238248d0091fd60684cf20e50c4a0b28ebfb6c07b628961a88d243d3d61fe",
                           "baac51fe54ea52fbc1647d96245cbf7622dacd7b502c5409dfe142eb51afda63"),
}


def references():
    prior = {(r["binary_sha256"], r["input_sha256"]) for r in mixed_transfer.prior_rows()}
    known = {binary for binary, _ in prior}
    rows = []
    for study in STUDIES:
        plan, samples = child_samples.acquisition(study, STUDIES[study])
        for spec in plan["cases"]:
            name = spec["workload_id"]
            # The divider study reused a dependency control and the old GCD input.
            if name in ("div_large_serial", "gcd") or spec.get("split") == "anchor":
                continue
            binary = spec["binary_sha256"]
            pair = binary, spec["input_sha256"]
            require(pair not in prior, "repeated division input")
            prior.add(pair)
            verified(bytes.fromhex(spec["stdin_hex"]), spec["input_sha256"])
            verified(bytes.fromhex(spec["stdout_hex"]), spec["expected_sha256"])
            solver = spec["archive_member"].split("/")[-2]
            rows.append(dict(case=name, solver=solver, problem="gcd" if study.startswith("gcd_") else solver,
                             cohort="known_elf" if binary in known else "new_elf", study=study, language="RUST2024",
                             archive_sha256=plan["archives_sha256"][spec["binary_archive"]], gce_samples_ns=samples[name],
                             **{k: spec[k] for k in (*child_samples.HASHES, "binary_archive", "archive_member", "stdin_hex")}))
    require(model.fingerprint(rows) == REFERENCE, "different division references")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different division inputs")
    for row, binary in child_samples.archived_programs(rows):
        yield row, binary, verified(bytes.fromhex(row["stdin_hex"]), row["input_sha256"])


def comparisons(rows, estimates):
    groups = defaultdict(list)
    for row, ns in zip(rows, estimates, strict=True):
        twice = model.native.twice_median(row["gce_samples_ns"])
        groups[row["cohort"]].append((row["binary_sha256"], abs(2 * ns - twice), twice))
    return {label: dict(n=len(batch), executables=len({binary for binary, _, _ in batch}),
                        within_20pct=sum(5 * error <= target for _, error, target in batch),
                        within_30pct=sum(10 * error <= 3 * target for _, error, target in batch))
            for label, batch in groups.items()}
