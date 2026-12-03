"""Build the sealed 32-target component-clock enrollment from its public parent."""
import argparse
import gzip
import importlib.util
import json
from pathlib import Path
from statistics import median
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / "anonymous_pages"
spec = importlib.util.spec_from_file_location("anonymous_prepare", PARENT / "prepare.py")
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)

PARENT_COMMIT = "af38fcf797fee55e047638b0fdcfeb13f5e5a06d"
PARENT_REG = "4ffe51fe09f38622e8ae7867e870842907b80a4b8d17e7233c633c31a561d350"
PARENT_KIT = "df7af08539d1f2dde9ef3a8c5e0eb06e4cf5ff0401c555e60493e3083ee3192a"
NEW_PROBLEMS = ("bfs_grid", "fenwick")
digest = previous.digest
encoded = previous.encoded


def reference(aonohako, reg):
    raw = previous.git_file(aonohako, previous.STANDARD_COMMIT, f"{previous.STANDARD_DIR}/evidence/gce/trials.jsonl.gz")
    if digest(raw) != reg["reference_controls_journal_sha256"]:
        raise ValueError("changed archived pinned GCE journal")
    rows = [json.loads(line) for line in gzip.decompress(raw).splitlines()]
    result = {}
    for key in reg["controls"]:
        runs = [r for r in rows if r["case"] == key and r["policy"] == "off"]
        if (sorted(r["rep"] for r in runs) != list(range(7)) or
                any(r["returncode"] != 0 or r["affinity"] != [1] or r["effective_thp_disable"] != 1
                    or r["user_ns"] + r["system_ns"] != r["cpu_ns"] for r in runs)):
            raise ValueError(f"incomplete standardized GCE control {key}")
        result[key] = {k: median(r[k] for r in runs) for k in ("cpu_ns", "user_ns", "system_ns")}
        if result[key]["cpu_ns"] != reg["reference_controls"][key] or min(result[key].values()) <= 0:
            raise ValueError(f"unusable GCE control reference {key}")
    return result


def schedule(cases, host, reps, mode):
    return [[k, rep, mode] for rep in range(reps) for k in
            sorted(cases, key=lambda name: digest(f"component-cpu-v1/{host}/{rep}/{name}".encode()))]


def build(args):
    prior_bytes = (PARENT / "registration.json").read_bytes()
    prior = json.loads(prior_bytes)
    registered = PARENT / "workloads.tar.gz"
    if digest(prior_bytes) != PARENT_REG or digest(registered.read_bytes()) != prior["payload_sha256"] or prior["payload_sha256"] != PARENT_KIT:
        raise ValueError("different parent registration or workload payload")
    with tempfile.TemporaryDirectory() as tmp:
        extra, additions = previous.contest_files(args.durante, Path(tmp), args.javac, args.erl, problem_names=NEW_PROBLEMS)
    manifest = json.loads(extra.pop("manifest.json"))
    targets = prior["targets"] + additions
    keys = [r["case"] for r in targets]
    controls = prior["controls"]
    if len(set(keys)) != 32 or len(set(controls)) != 24 or set(controls) & set(keys):
        raise ValueError("changed target or control set")
    orders = {h: schedule(controls, h, 3, "off") + schedule(keys, h, 3, "off") for h in previous.CLOUD}
    orders["gce"] = schedule(keys, "gce", 7, "default")
    trial = encoded(dict(orders=orders, parent_payload_sha256=PARENT_KIT))
    guest = (HERE / "guest.py").read_bytes()
    with tarfile.open(registered) as old, args.output.open("xb") as stream:
        old_manifest = json.load(old.extractfile("contest/manifest.json"))
        if set(old_manifest["files"]) & set(manifest["files"]):
            raise ValueError("new contest artifact collides with a prior path")
        merged = encoded({"files": old_manifest["files"] | manifest["files"],
                          "targets": old_manifest["targets"] + manifest["targets"]})
        with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as new:
            for member in old:
                if member.name in ("trial.json", "contest/manifest.json"):
                    continue
                data = old.extractfile(member)
                if member.name == "guest.py":
                    member.name = "anonymous_guest.py"
                new.addfile(member, data)
            for name, data in sorted(extra.items()):
                previous.add(new, "contest/" + name, data)
            previous.add(new, "contest/manifest.json", merged)
            previous.add(new, "guest.py", guest)
            previous.add(new, "trial.json", trial)
    reg = dict(prior, parent_commit=PARENT_COMMIT, parent_registration_sha256=PARENT_REG,
               parent_payload_sha256=PARENT_KIT, anonymous_guest_sha256=prior["guest_sha256"],
               previous_targets=[v["case"] for v in prior["targets"]], unseen_targets=[v["case"] for v in additions],
               targets=targets, orders=orders, reference_components=reference(args.aonohako, prior),
               trial_sha256=digest(trial), payload_sha256=digest(args.output.read_bytes()),
               guest_sha256=digest(guest), contest_manifest_sha256=digest(merged),
               acceptance="All 32 primary estimates within 30% inclusive of new ordinary pinned GCE medians. "
                          "Missing hosts, required components or estimates cannot pass.",
               model="For every worker and CPU component separately, take the median of the 24 ratios of archived "
                     "standardized GCE seven-run control medians to the new standardized three-run worker control medians. "
                     "Charge scale_user*user_ns + max(0,scale_system*system_ns - "
                     "price*min(minor_faults,total_peak_rss_kib/4)). The same controls, formula and fixed page price "
                     "apply to all submissions. A nonpositive control median for either required component makes that "
                     "worker's component clock unavailable. Three independent executions per worker, worker median, "
                     "second-smallest of five. Report ordinary CPU and shared-scale total-RSS baselines from identical runs. "
                     "Compare the 24 previous and eight held-out BFS and Fenwick implementations to seven native repetitions. "
                     "No anonymous RSS sampling or JVM flag changes in timed work.")
    args.registration.write_bytes(encoded(reg))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("durante", "aonohako", "output", "registration"):
        cli.add_argument("--" + option, type=Path, required=True)
    cli.add_argument("--javac", default="javac")
    cli.add_argument("--erl", default="erl")
    build(cli.parse_args())
