"""Verify the registered standalone native runs bracketing a metered measurement."""
from collections import defaultdict
import gzip
from io import BytesIO
import tarfile

from . import default_model as model
from .archive_panel import digest, verified
from .working_set import registered
from collect import require, uint

HASHES = ("binary_sha256", "input_sha256", "expected_sha256")


def acquisition(study, pins):
    folder, platform_hash, dataset_hash, receipts_hash = pins
    prefix = "results/" + folder + "/"
    host = model.decode_report(registered(prefix + "platform.json", platform_hash))
    plan = model.decode_report(registered(study + "/protocol.json", host["protocol_sha256"]))
    data = gzip.decompress(registered(prefix + "dataset.json.gz", dataset_hash))
    run = model.decode_report(verified(data, host["dataset_sha256"]))
    trace = model.decode_report(gzip.decompress(registered(prefix + "placement.json.gz", host["placement_sha256"])))
    require(host["cpu_platform"] == "AMD Milan" and host["cpu_model"] == "AMD EPYC 7B13"
            and host["threads_per_core"] == host["benchmark_cpu"] == run["cpu"] == 1
            and run["complete"] is True and host["collector_exit"] == 0 and trace["cpuset_effective"] == "1"
            and trace["guest_id_sha256"] == host["guest_id_sha256"]
            and trace["dataset_sha256"] == host["dataset_sha256"] and trace["collector_pid"] == run["collector_pid"]
            and run.get("inputs_before") == run.get("inputs_after")
            and run["protocol_sha256"] == host["protocol_sha256"], "wrong native acquisition")
    events = defaultdict(list)
    for kind, _, cpu, pid, *details in trace["events"]:
        events[pid].append((kind, cpu, *details))
    cases = {c["workload_id"]: c for c in plan["cases"]}
    samples = defaultdict(list)
    raw = registered(prefix + "receipts.tar.xz", receipts_hash)
    with tarfile.open(fileobj=BytesIO(raw), mode="r:xz") as bundle:
        for i, trial in enumerate(run["samples"], 1):
            name, rep = trial["workload_id"], trial["repetition"]
            spec = cases[name]
            require(rep == 1 + len(samples[name]) // 2 and all(trial[k] == spec[k] for k in HASHES)
                    and host["workloads_sha256"][name] == spec["binary_sha256"], "different native trial")
            for phase in ("native_before", "native_after"):
                path = f"samples/{i:02d}-{name}-{rep}/{phase}/"
                obs = trial[phase]
                receipt = model.decode_report(bundle.extractfile(path + "phase.json").read())
                ns = uint(obs["user_ns"], "user CPU") + uint(obs["system_ns"], "system CPU")
                require(model.exact_object(receipt, obs) and obs["exit_code"] == 0 and obs["cpu_time_ns"] == ns > 0
                        and not bundle.extractfile(path + "stderr").read()
                        and digest(bundle.extractfile(path + "stdout").read()) == obs["stdout_sha256"]
                        == spec["expected_sha256"] and events[obs["pid"]] == [
                            ("fork", 1, run["collector_pid"]), ("exec", 1, f"/study/elfs/{name}/Main"), ("exit", 1)],
                        "wrong native receipt or placement")
                samples[name].append(ns)
    require(all(len(samples[name]) == 2 * plan.get("rounds", 3) for name in cases), "missing native trial")
    return plan, samples


def archived_programs(rows):
    binaries = {}
    for row in rows:
        key = row["binary_sha256"]
        if key not in binaries:
            raw = registered(row["binary_archive"].removeprefix("experiments/"), row["archive_sha256"])
            with tarfile.open(fileobj=BytesIO(raw), mode="r:xz") as bundle:
                binaries[key] = verified(bundle.extractfile(row["archive_member"]).read(), key)
        yield row, binaries[key]
