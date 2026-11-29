"""Collect raw CPU and child page-fault counts for the registered width matrix."""
import hashlib
import json
import os
from pathlib import Path
import resource
import sys

import base_guest
import reuse_guest


def main(phase):
    root = base_guest.ROOT
    plan = json.loads((root / "plan.json").read_bytes())
    if phase not in ("primary", "repeat") or os.sched_getaffinity(0) != {1}:
        raise ValueError("unexpected phase or CPU affinity")
    for name, case in plan["cases"].items():
        if base_guest.sha(root / "bin" / name) != case["elf_sha256"] or base_guest.sha(root / case["stdin"]) != case["stdin_sha256"]:
            raise ValueError("changed ELF or input")
    for name, digest in plan["clients"].items():
        if base_guest.sha(root / name) != digest:
            raise ValueError("changed collector")
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    host = dict(phase=phase, cpus=[1], boot_sha256=hashlib.sha256(boot.encode()).hexdigest(),
                plan_sha256=base_guest.sha(root / "plan.json"), before=reuse_guest.ticks())
    with (base_guest.OUT / "trials.jsonl").open("x") as out:
        for i, (arm, name) in enumerate(base_guest.schedule(plan, phase)):
            before = resource.getrusage(resource.RUSAGE_CHILDREN)
            if arm == "latency":
                row = base_guest.trial(i, name, arm, plan["cases"][name], plan["protocol"]["modes"][arm])
            else:
                row = reuse_guest.trial(i, arm, name, plan)
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            row.update(minor_faults=after.ru_minflt-before.ru_minflt, major_faults=after.ru_majflt-before.ru_majflt)
            out.write(json.dumps(row) + "\n")
            out.flush()
    host["after"] = reuse_guest.ticks()
    (base_guest.OUT / "platform.json").write_text(json.dumps(host) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
