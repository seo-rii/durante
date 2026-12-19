"""Previously unused C++ inputs from four standalone Milan collections.

Keep the first nine native rounds per ELF/input pair as the reference.
Four cases also have a separate nine-round repeat. Calibration and deadline
runs supply no timings here.
"""
from io import BytesIO
from itertools import combinations
import json
from pathlib import Path
from statistics import median
import subprocess
import tarfile
import tempfile

from . import component_holdout, default_model as model, revision
from .archive_panel import digest, git, verified
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "native-holdout.json.gz"
REFERENCE = "4fb493dfcb27a0b76a97737c199009fa26dc290487560c70f0baa0eacbdb07f3"
PRIOR = "2b3f5e16108fffe36de0d62d0971a9faefbf91fd4f05db28f1823b3b958a00c9"
STUDIES = {
    "deadline-accuracy": ("deadline_accuracy/plan.json",
                          "b08c3a1e8f4e9f71fa681822bc0222051754080dfa13f51361ba749c6432d41a"),
    "deadline-exact-one": ("deadline_accuracy/exact-plan.json",
                           "9bed37b6b7d1e7134222ea1dc05da2db10890ee3a1ec1390c36b4337bf771375"),
    "calibrated-limits": ("calibrated_limits/plan.json",
                          "85286f3d077e89dc878f2967988063b5bc26882ab5c87e3c1f33e5e3f2a7ae97"),
    "shape-calibration": ("shape_calibration/plan.json",
                          "0e433d27336005ecd0d072f49226fa6bf487fa341aec7dbc4bc0b10237568732"),
}


def prior_pairs():
    seen = component_holdout.prior_pairs()
    for stem in ("component-holdout", "paired-limits", "divide-controls", "rome"):
        data = revision.read(model.HERE / (stem + ".json.gz"))
        for r in data["rows" if stem == "rome" else "reference"]:
            seen.add((r["binary_sha256"], r["input_sha256"]))
    for folder in ("", "followup/"):
        path = "experiments/results/gce-dependency-pairs/" + folder + "fixtures.json"
        for r in json.loads(git(model.HERE.parents[1], path, "HEAD"))["cases"]:
            seen.add((r["binary_sha256"], r["input_sha256"]))
    require(model.fingerprint(sorted(seen)) == PRIOR, "changed prior solver/input pairs")
    return seen


def samples(panel, plan, plan_hash, files):
    report = model.decode_report(files["summary.json"])
    require(report["plan_sha256"] == plan_hash and report["affinity"] == [1] and report["cgroup_cpus"] == "1"
            and report["steal_delta"] == 0 and plan["native_rounds"] == 9, "different native plan or CPU")
    rows = []
    for case in plan["cases"]:
        if case["split"] != "holdout":
            continue
        stdin = case["stdin"].encode()
        key = digest(stdin)
        require(files["inputs/" + key] == stdin, "different native input")
        rows.append(dict(case=case["case_id"], problem=case["program"], panel=panel, language="CPP20",
                         binary_sha256=case["binary_sha256"], input_sha256=key, stdin=case["stdin"],
                         expected_sha256=digest(case["stdout"].encode()), gce_samples_ns=[]))
    # Both collectors rotate the case-ID digest order by one place per round.
    order = sorted(rows, key=lambda r: digest(r["case"].encode()))
    schedule = ((n + 1, row) for n in range(9) for row in order[n:] + order[:n])
    for i, ((rep, row), trial) in enumerate(zip(schedule, report["native"], strict=True)):
        path = f"native/{i:03d}/"
        ns = 1000 * (uint(trial["user_us"], "user") + uint(trial["sys_us"], "system"))
        require(uint(trial["sequence"], "sequence") == i and uint(trial["round"], "round") == rep
                and trial["case_id"] == row["case"]
                and uint(trial["pid"], "pid") > 0 and uint(trial["cpu_ns"], "CPU") == ns > 0
                and not files[path + "stderr"] and trial["stdout_sha256"] == row["expected_sha256"]
                == digest(files[path + "stdout"]), "different native receipt")
        row["gce_samples_ns"].append(ns)
    return rows


def references():
    prior = prior_pairs()
    rows, sources, hosts = {}, {}, set()
    for panel, (plan_path, pin) in STUDIES.items():
        base = "results/gce-" + panel + "/"
        record = model.decode_report(registered(base + "collection.json", pin))
        host = record["platform"]
        require(host["cpu_platform"] == "AMD Milan" and host["machine_type"] == "n2d-standard-4"
                and host["threads_per_core"] == 1 and host["creation"] not in hosts, "different or reused Milan VM")
        hosts.add(host["creation"])
        # The shape study binds the two shared calibrated-limits sources.
        for path, sha in record["input_sources_sha256"].items():
            if path.endswith(".cpp"):
                source = path.removeprefix("experiments/"), sha
                require(sources.setdefault(Path(path).stem, source) == source, "different native source")
        plan_hash = record["input_sources_sha256"]["experiments/" + plan_path]
        plan = model.decode_report(registered(plan_path, plan_hash))
        raw = registered(base + "output.tar.xz", record["output_sha256"])
        with tarfile.open(fileobj=BytesIO(raw), mode="r|xz") as bundle:
            files = {m.name.removeprefix("output/"): bundle.extractfile(m).read() for m in bundle
                     if m.isfile() and m.name.startswith(("output/summary.json", "output/inputs/", "output/native/"))}
        for row in samples(panel, plan, plan_hash, files):
            key = row["binary_sha256"], row["input_sha256"]
            if key in prior:
                continue
            if key in rows:
                original = rows[key]
                require(original["panel"] != panel and "peer_panel" not in original
                        and all(original[k] == row[k] for k in ("case", "problem", "expected_sha256")),
                        "different or duplicate native repeat")
                original.update(peer_panel=panel, peer_samples_ns=row["gce_samples_ns"])
            else:
                rows[key] = row
    for row in rows.values():
        row["source"], row["source_sha256"] = sources[row["problem"]]
    return list(rows.values())


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different native holdout")
    flags = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            name = row["problem"]
            if name not in binaries:
                source, binary = Path(tmp) / (name + ".cpp"), Path(tmp) / name
                source.write_bytes(registered(row["source"], row["source_sha256"]))
                subprocess.run(["g++", *flags, "-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2",
                                "-Wl,--build-id=none", source, "-o", binary], check=True)
                binaries[name] = binary.read_bytes()
            elf = verified(binaries[name], row["binary_sha256"])
            yield row, elf, verified(row["stdin"].encode(), row["input_sha256"])


def comparisons(rows, estimates):
    """Rank inputs to one executable on one VM. Keep repeated trials separate."""
    groups, repeats = {}, []
    for row, ns in zip(rows, estimates, strict=True):
        groups.setdefault((row["panel"], row["binary_sha256"]), []).append((row["gce_samples_ns"], ns))
        if "peer_samples_ns" in row:
            repeats.append(all(10 * abs(ns - t) <= 3 * t for t in
                               (median(row["gce_samples_ns"]), median(row["peer_samples_ns"]))))
    stable = []
    for group in groups.values():
        for (a, x), (b, y) in combinations(group, 2):
            if max(a) < min(b) or max(b) < min(a):
                stable.append((median(a) - median(b)) * (x - y) > 0)
    return dict(stable=len(stable), stable_correct=sum(stable), repeated=len(repeats), both_within_30pct=sum(repeats))
