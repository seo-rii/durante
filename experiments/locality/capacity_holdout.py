"""Three full contest inputs, each run by three solvers on two Milan boots.

These are new pairs for the locality evaluation. The earlier capacity study
used the intended implementation as a reference for each pair of alternatives.
Keep its two native wait4 series separate and ignore the cache probe timings.
"""
from io import BytesIO
from itertools import groupby
from pathlib import Path
import tarfile
import tempfile

from . import default_model as model, milan_transfer, order_holdout, orders, radix_holdout, relaxation_holdout, revision
from .archive_panel import git, verified
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "capacity-holdout.json.gz"
REFERENCE = "adb0dbf2a9811d090b9baf0d327fd9fe89719ff9f2a7b2fe87d63f95dfeb6edc"
PRIOR = "1f1f4cd4ec05682de0834714711f2aaf5d2a542adc135ae5707b43ebeec077d2"
PANEL = "capacity_milan"
ROOT = "capacity_misses/milan/"
COMMIT = "eb28afa52558cd2772cf79a88e2136b812a94421"
# The registration commit recorded the study on a separate branch. Its
# parent contains the identical generator and solvers in the shared history.
SOURCE_COMMIT = "db2613f00bb9634f2c585c2fa5b016f7faf4d796"
REGISTRATION = "3a65e6329eda2ec5a1d8bf1a1e248f8ea953c7b71d380d44daf124518b15c613"
CLOUD = "ac360f048bdafec40553e1f1b47b87b6ce0dd9f908a1d2db206351dc28682a2a"
GENERATOR = "tests/contest/problems.py"


def prior_pairs():
    pairs = order_holdout.prior_pairs()
    for panel in (order_holdout, relaxation_holdout, radix_holdout, milan_transfer):
        rows = revision.read(panel.ARCHIVE)["reference"]
        require(model.fingerprint(rows) == panel.REFERENCE, "changed earlier transfer references")
        pairs.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(len(pairs) == 3156 and model.fingerprint(sorted(pairs)) == PRIOR, "different prior capacity pairs")
    return pairs


def samples(plan, phase, trials, trace):
    # This guest reversed the case list before rotating each round on
    # the second boot. The DAG study instead reversed the entire journal.
    require(phase in orders.BOOTS, "unknown capacity boot")
    if phase == "repeat":
        plan = dict(plan, cases=dict(reversed(plan["cases"].items())))
    for row in trials:
        if row["arm"] == "native":
            require(uint(row["cpu_us"], "cpu") == row["user_us"] + row["system_us"], "different capacity CPU")
    return relaxation_holdout.samples(plan, "primary", trials, trace)


def journal(phase, host, reg, plan):
    raw = registered(ROOT + "evidence/" + phase + ".tar.gz", host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        trials = list(map(model.decode_report, archive.extractfile("output/trials.jsonl")))
        trace = archive.extractfile("output/exec-trace.txt").read().decode()
    # Earlier guests used cpu_before/cpu_after for the same CPU1 tick records.
    place.update(before=place["cpu_before"], after=place["cpu_after"])
    order_holdout.verify_host(phase, host, reg, place, len(trials))
    require(place["cpus"] == [1] and host["registration_commit"] == COMMIT, "different capacity worker")
    return samples(plan, phase, trials, trace)


def references():
    reg = model.decode_report(registered(ROOT + "registration.json", REGISTRATION))
    cloud = model.decode_report(registered(ROOT + "evidence/cloud.json", CLOUD))
    payload = {f["path"]: f["sha256"] for f in reg["files"]}
    plan = relaxation_holdout.milan()
    registered(ROOT + "guest.py", payload["guest.py"])
    require(reg["freeze_commit"] == COMMIT and payload["plan.json"] == relaxation_holdout.MILAN
            and plan["protocol"]["cpu"] == 1 and len(payload) == len(reg["files"])
            and all(cloud["primary"][k] != cloud["repeat"][k] for k in ("boot_sha256", "instance_id", "boot_disk_id")),
            "different capacity registration")
    first, second = [journal(boot, cloud[boot], dict(reg, payload=payload), plan) for boot in orders.BOOTS]
    prior = prior_pairs()
    binaries, inputs = {b for b, _ in prior}, {s for _, s in prior}
    rows = []
    for problem, names in plan["protocol"]["groups"].items():
        for name in names:
            c = plan["cases"][name]
            require(c["binary"] == name and not c["args"] and c["meta"]["problem"] == problem
                    and payload["bin/" + name] == c["elf_sha256"] and payload[c["stdin"]] == c["stdin_sha256"],
                    "unregistered capacity submission")
            # Only the three relaxation solvers have been seen before.
            require(c["stdin_sha256"] not in inputs and (c["elf_sha256"] in binaries) == (problem == "dijkstra"),
                    "different capacity overlap")
            rows.append(dict(case=PANEL + "/" + name, panel=PANEL, language="CPP20", problem=problem,
                             solver=c["meta"]["variant"], original_role=c["role"], source_sha256=c["source_sha256"],
                             generator_sha256=payload[GENERATOR], binary_sha256=c["elf_sha256"],
                             input_sha256=c["stdin_sha256"], expected_sha256=c["expected_sha256"],
                             gce_samples_ns=first[name], peer_samples_ns=second[name]))
    require(model.fingerprint(rows) == REFERENCE, "different capacity references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different capacity holdout")
    root = model.HERE.parents[1]
    fixture = verified(git(root, GENERATOR, SOURCE_COMMIT), rows[0]["generator_sha256"])
    gen = {}
    exec(compile(fixture, GENERATOR, "exec"), gen)
    flags = ["-std=c++20", *relaxation_holdout.milan()["flags"]]
    with tempfile.TemporaryDirectory() as tmp:
        for problem, group in groupby(rows, key=lambda row: row["problem"]):
            data = gen["generate"](problem, "full")
            answer = gen["reference"](problem, data).encode()
            for row in group:
                verified(data, row["input_sha256"])
                verified(answer, row["expected_sha256"])
                solver = row["solver"]
                path = (f"tests/contest/{problem}/sol.cpp" if solver == "intended" else
                        f"experiments/judge_disagreement/variants/{problem}/{solver}.cpp")
                source = Path(tmp) / Path(path).name
                source.write_bytes(verified(git(root, path, SOURCE_COMMIT), row["source_sha256"]))
                elf = order_holdout.build(args, source, flags, row["binary_sha256"])
                packet = row, elf, data
                yield (*packet, answer) if with_oracle else packet


def comparisons(rows, estimates):
    return order_holdout.comparisons(rows, estimates)
