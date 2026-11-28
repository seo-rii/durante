"""Use identical launcher paths for serial comparisons between two registered counters."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import sys

from base_guest import OUT, ROOT, schedule, sha
from reuse_base import ticks, trial


def main(phase):
    plan = json.loads((ROOT / "plan.json").read_bytes())
    if phase not in ("primary", "repeat") or os.sched_getaffinity(0) != {1}:
        raise ValueError("incorrect phase or placement")
    for name, case in plan["cases"].items():
        if sha(ROOT / "bin" / name) != case["elf_sha256"] or sha(ROOT / case["stdin"]) != case["stdin_sha256"]:
            raise ValueError("changed program or input")
    for name, digest in plan["clients"].items():
        if sha(ROOT / name) != digest:
            raise ValueError("changed client")
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    host = dict(phase=phase, cpus=[1], boot_sha256=hashlib.sha256(boot.encode()).hexdigest(),
                before=ticks(), plan_sha256=sha(ROOT / "plan.json"))
    with (OUT / "trials.jsonl").open("x") as stream:
        for i, (arm, name) in enumerate(schedule(plan, phase)):
            measuring = arm in ("clean", "inline")
            if measuring:
                filename = arm + ".so"
                shutil.copyfile(ROOT / filename, ROOT / "reuse.so")
                if sha(ROOT / "reuse.so") != plan["clients"][filename]:
                    raise ValueError("incorrect installed diagnostic")
            row = trial(i, "joint" if measuring else arm, name, plan)
            row["arm"] = arm
            if measuring:
                row["reuse_sha256"] = plan["clients"][filename]
            stream.write(json.dumps(row) + "\n")
            stream.flush()
    host["after"] = ticks()
    (OUT / "platform.json").write_text(json.dumps(host) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
