"""Eight unused solver/input pairs from the paired Milan submissions study.

Rice Window is a new binary, Scrivener Lifting has been seen on other inputs.
Seven inputs already have v15 measurements of the original implementation.
Keep its three native rounds per boot for ordering only. The eighth original,
rice/uniform, was a calibration case and stays out of both comparisons.

Labels are the nine uninstrumented wait4 rounds per boot. The old study's
profiles, scaling, predictions and hypothetical deadlines supply no labels.
"""
from collections import defaultdict
from io import BytesIO
from itertools import groupby
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from . import contest_holdout, default_model as model, margin_holdout, orders, revision
from .archive_panel import digest, verified
from .native_holdout import comparisons as comparisons
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "alternative-holdout.json.gz"
REFERENCE = "8d54811094d61f437dcc3fdbb647e6ab51880b8664f6b4f0c7dbb5e6e1131141"
PRIOR = "69d050f23215b8cf386d9af652614dcb9d0d3596db95955a0f16abb97ca299ad"
PANEL = "contest-submissions"
COLLECTIONS = ("83dd1ebf4d63d6aed5e77a1209b2a0c948119fd64c8f9598d53996d71d270417",
               "1183aff0943bd9b03b5e75ec56ee5d973a9e124579da2a57fd91b73c709ce767")


def prior_pairs():
    seen = margin_holdout.prior_pairs()
    rows = revision.read(margin_holdout.ARCHIVE)["reference"]
    require(model.fingerprint(rows) == margin_holdout.REFERENCE, "changed margin registration")
    seen.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(model.fingerprint(sorted(seen)) == PRIOR, "changed prior solver/input pairs")
    return seen


def schedule(plan):
    cases = sorted(plan["cases"], key=lambda c: digest(c["case_id"].encode()))
    roles = ("reference", "submission")
    for i, case in enumerate(cases):
        for role in (reversed(roles) if i % 2 else roles):
            yield case, role, "profile", 0
    for role in roles:
        for rep in range(plan[role + "_rounds"]):
            offset = rep % len(cases)
            for case in cases[offset:] + cases[:offset]:
                yield case, role, "native", rep + 1


def samples(plan, freeze, run, trace, stats):
    place = run["placement"]
    require(run["plan_sha256"] == freeze["plan_sha256"] and uint(place["cpu"], "CPU") == plan["cpu"] == 1
            and run["cgroup_allowed_cpus"] == "1" and place["machine"] == "x86_64"
            and uint(run["cpu_steal_ticks"], "steal") == 0
            and re.findall(r"^(?:overrun|commit overrun|dropped events): (\d+)$", stats, re.M) == ["0"] * 6,
            "different contest placement or incomplete trace")
    events = defaultdict(list)
    for cpu, path, pid in re.findall(r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", trace):
        events[int(pid)].append((int(cpu), Path(path).name))
    result = defaultdict(list)
    for seq, (slot, trial) in enumerate(zip(schedule(plan), run["rows"], strict=True)):
        case, role, kind, rep = slot
        program = case["program" if role == "reference" else "submission"]
        require(uint(trial["sequence"], "sequence") == seq and uint(trial["rep"], "rep") == rep
                and trial["case_id"] == case["case_id"] and trial["kind"] == kind and trial["role"] == role
                and trial["program"] == program and trial["elf_sha256"] == case[role + "_elf_sha256"]
                == freeze["hashes"][program] and trial["stdin_sha256"] == case["stdin_sha256"]
                and trial["stdout_sha256"] == case["stdout_sha256"] and uint(trial["exit_code"], "exit") == 0,
                "different submission trial")
        if kind == "native":
            us = uint(trial["user_us"], "user") + uint(trial["sys_us"], "system")
            pid = uint(trial["launcher_pid"], "pid")
            require(uint(trial["cpu_us"], "CPU") == us > 0 and pid > 0 and events.pop(pid, []) == [(1, program)],
                    "different native CPU receipt")
            result[case["case_id"], role].append(1000 * us)
    return place["boot_sha256"], result


def journal(folder, record, plan):
    host = record["platform"]
    require(host["cpu_platform"] == "AMD Milan" and host["machine_type"] == "n2d-standard-4"
            and host["threads_per_core"] == 1, "different Milan platform")
    raw = registered(folder + "output.tar.gz", record["output_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as bundle:
        run = model.decode_report(bundle.extractfile("output/run.json").read())
        trace = bundle.extractfile("output/exec-trace").read().decode()
        stats = bundle.extractfile("output/trace-stats").read().decode()
    return samples(plan, record["freeze"], run, trace, stats)


def original_inputs():
    """Bind the old input archives, original reference ELF and common oracle."""
    result = {}
    for panel in ("contest-deadlines", "contest-warm", "contest-scale"):
        _, record = contest_holdout.collection(panel, 0)
        folder = "contest_accuracy" if panel == "contest-deadlines" else panel.replace("-", "_")
        path = folder + "/plan.json"
        sources = record["input_sources_sha256"]
        plan = model.decode_report(registered(path, sources["experiments/" + path]))
        for path, sha in sources.items():
            if path.endswith(("/rice.cpp", "/scrivener.cpp")):
                registered(path.removeprefix("experiments/"), sha)
        for c in plan["cases"]:
            if c["program"] in ("rice", "scrivener"):
                key = c["stdin_sha256"]
                require(key not in result, "duplicate contest input")
                result[key] = panel, c
    return result


def references():
    prior, original = prior_pairs(), original_inputs()
    folders = ("results/gce-" + PANEL + "/", "results/gce-" + PANEL + "-repeat/")
    records = [model.decode_report(registered(f + "collection.json", h))
               for f, h in zip(folders, COLLECTIONS, strict=True)]
    freeze = records[0]["freeze"]
    require(freeze == records[1]["freeze"] and records[0]["platform"]["creation"] != records[1]["platform"]["creation"],
            "different payload or repeated Milan acquisition")
    files = freeze["study_files"]
    require(files["plan.json"] == freeze["plan_sha256"], "different contest plan")
    plan = model.decode_report(registered("contest_submissions/plan.json", freeze["plan_sha256"]))
    for name in {"bench.py", *(c["submission"] + ".cpp" for c in plan["cases"])}:
        registered("contest_submissions/" + name, files[name])
    require(plan["reference_rounds"] == 3 and plan["submission_rounds"] == 9, "different native rounds")
    (boot, first), (other, second) = [journal(f, r, plan) for f, r in zip(folders, records, strict=True)]
    require(boot != other, "repeated Milan boot")
    rows = []
    for case in plan["cases"]:
        name, solver = case["case_id"], case["submission"]
        key, binary = case["stdin_sha256"], case["submission_elf_sha256"]
        panel, old = original[key]
        shared = (old["binary_sha256"], key) in prior
        require(old["case_id"] == name and old["binary_sha256"] == case["reference_elf_sha256"]
                and old["stdout_sha256"] == case["stdout_sha256"] and shared == (old["split"] == "holdout"),
                "different original contest registration")
        require((binary, key) not in prior, "reused submission pair")
        prior.add((binary, key))
        row = dict(case=name + "/" + solver, problem=case["program"], panel=PANEL, solver=solver, language="CPP20",
                   source="contest_submissions/" + solver + ".cpp", source_sha256=files[solver + ".cpp"],
                   binary_sha256=binary, input_panel=panel, input_sha256=key, expected_sha256=case["stdout_sha256"],
                   gce_samples_ns=first[name, "submission"], peer_samples_ns=second[name, "submission"])
        if shared:
            row["original"] = dict(binary_sha256=old["binary_sha256"], gce_samples_ns=first[name, "reference"],
                                   peer_samples_ns=second[name, "reference"])
        rows.append(row)
    require(model.fingerprint(rows) == REFERENCE, "different alternative registration")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different alternative registration")
    flags = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for panel, group in groupby(rows, key=lambda r: r["input_panel"]):
            payload = contest_holdout.files(*contest_holdout.collection(panel, 0), inputs_only=True)
            for row in group:
                program = row["solver"]
                if program not in binaries:
                    src, binary = Path(tmp) / (program + ".cpp"), Path(tmp) / program
                    src.write_bytes(registered(row["source"], row["source_sha256"]))
                    subprocess.run(["g++", *flags, "-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2",
                                    "-Wl,--build-id=none", src, "-o", binary], check=True)
                    binaries[program] = binary.read_bytes()
                key = row["input_sha256"]
                yield row, verified(binaries[program], row["binary_sha256"]), verified(payload["inputs/" + key], key)


def ordering(rows, estimates, previous):
    """Join same-client ordinary estimates by exact (ELF, stdin) for seven original implementations."""
    paired, times = [], []
    for row, ns in zip(rows, estimates, strict=True):
        if "original" in row:
            old, key = row["original"], row["input_sha256"]
            paired.extend([row, dict(old, problem=row["problem"], input_sha256=key)])
            times.extend([ns, previous[old["binary_sha256"], key]])
    return orders.ordering(paired, times)
