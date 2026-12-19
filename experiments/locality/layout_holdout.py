"""Compare rolling, row-major and column-major LCS tables on two Milan boots.

These six pairs use one pair of strings in both orders. Native CPU medians
are only 4.121 to 8.410 ms and include process startup and allocation.
The panel tests short runs on one problem. It cannot establish accuracy
on longer workloads or on a population of independent LCS inputs.
"""
from io import BytesIO
from pathlib import Path
from statistics import median
import tarfile
import tempfile

from . import capacity_holdout, default_model as model, order_holdout, orders, relaxation_holdout
from .archive_panel import verified
from .working_set import registered
from collect import require


ARCHIVE = model.HERE / "layout-holdout.json.gz"
REFERENCE = "9adada378e76acca65a626af91b8fdee1254cce84981eb4a968c9cf0c850858f"
PANEL = "lcs_layout"
ROOT = "capacity_misses/" + PANEL + "/"
COMMIT = "f11d7d8000ba81f10dad2283a25d432cd3ca516a"
REGISTRATION = "6f0e7ca99e6856a8195d3005f6b11ce5bab55a2274a61269a367635d2cc4a24e"
CLOUD = "fa3e1dc2ef9ecdf119ec00c98e170e2a736f1945b5c24ff53abc3bb2bf4dd86b"


def journal(phase, host, reg, plan):
    raw = registered(ROOT + "evidence/" + phase + ".tar.gz", host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        trials = list(map(model.decode_report, archive.extractfile("output/trials.jsonl")))
        trace = archive.extractfile("output/exec-trace.txt").read().decode()
    order_holdout.verify_host(phase, host, reg, place, len(trials))
    require(place["cpus"] == [1] and host["registration_commit"] == COMMIT, "different layout worker")
    # Both studies reverse the entire schedule on the second boot.
    return relaxation_holdout.samples(plan, phase, trials, trace)


def references():
    reg = model.decode_report(registered(ROOT + "registration.json", REGISTRATION))
    cloud = model.decode_report(registered(ROOT + "evidence/cloud.json", CLOUD))
    payload = reg["payload"]
    plan = model.decode_report(registered(ROOT + "frozen.json", payload["plan.json"]))
    for name, sha in plan["source_sha256"].items():
        registered(ROOT + name, sha)
    groups = {p: [p + "-" + s for s in ("roll", "row", "column")] for p in ("wide", "tall")}
    require(plan["protocol"]["groups"] == groups and plan["protocol"]["modes"]["native"] == []
            and plan["flags"] == orders.FLAGS and plan["compiler"] == "12.2.0"
            and all(cloud["primary"][k] != cloud["repeat"][k] for k in ("boot_sha256", "instance_id", "boot_disk_id")),
            "different layout registration")
    first, second = [journal(boot, cloud[boot], reg, plan) for boot in orders.BOOTS]
    # Check both the earlier 3,156 pairs and the original Milan contest panel.
    prior = capacity_holdout.prior_pairs()
    prior.update((c["elf_sha256"], c["stdin_sha256"]) for c in relaxation_holdout.milan()["cases"].values())
    binaries, inputs = {b for b, _ in prior}, {s for _, s in prior}
    rows = []
    for pattern, names in groups.items():
        for name in names:
            case = plan["cases"][name]
            require(case["stdin"] == "inputs/" + pattern and payload[case["stdin"]] == case["stdin_sha256"]
                    and payload["bin/" + name] == case["elf_sha256"], "unregistered layout solver or input")
            require(case["stdin_sha256"] not in inputs and case["elf_sha256"] not in binaries, "reused solver or input")
            rows.append(dict(case=PANEL + "/" + name, panel=PANEL, language="CPP20", problem="lcs",
                             pattern=pattern, solver=name.removeprefix(pattern + "-"),
                             source_sha256=plan["source_sha256"]["lcs.cpp"],
                             generator_sha256=plan["source_sha256"]["inputs.py"],
                             binary_sha256=case["elf_sha256"], input_sha256=case["stdin_sha256"],
                             expected_sha256=case["expected_sha256"], gce_samples_ns=first[name],
                             peer_samples_ns=second[name]))
    require(model.fingerprint(rows) == REFERENCE, "different layout references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different layout holdout")
    # The registered bit-parallel oracle is independent of the three C++ DP tables.
    fixture = registered(ROOT + "inputs.py", rows[0]["generator_sha256"])
    gen = {}
    exec(compile(fixture, ROOT + "inputs.py", "exec"), gen)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "lcs.cpp"
        source.write_bytes(registered(ROOT + source.name, rows[0]["source_sha256"]))
        binaries, cases = {}, {}
        for row in rows:
            pattern, key = row["pattern"], row["binary_sha256"]
            if pattern not in cases:
                a, b = gen["workload"](pattern)
                cases[pattern] = gen["encode"](a, b), gen["answer"](a, b)
            data, answer = cases[pattern]
            verified(data, row["input_sha256"])
            verified(answer, row["expected_sha256"])
            if key not in binaries:
                flags = [*orders.FLAGS, "-DSOLVER_" + row["solver"].upper()]
                binaries[key] = order_holdout.build(args, source, flags, key)
            packet = row, binaries[key], data
            yield (*packet, answer) if with_oracle else packet


def comparisons(rows, estimates):
    result = order_holdout.comparisons(rows, estimates)
    times = [median(r[k]) for r in rows for k in ("gce_samples_ns", "peer_samples_ns")]
    return dict(result, native_median_range_ns=[min(times), max(times)],
                limitation="Short runs include startup and allocation. The two inputs swap the same pair of strings.")
