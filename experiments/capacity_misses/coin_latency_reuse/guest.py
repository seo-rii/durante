"""Measure latency plus operand bytes alongside the registered repeated-store collector."""
import json
import hashlib
import os
from pathlib import Path
import resource
import sys

import base_guest
import reuse_guest


def main(phase):
    root, out = base_guest.ROOT, base_guest.OUT
    plan = json.loads((root / "plan.json").read_bytes())
    if phase not in ("primary", "repeat") or os.sched_getaffinity(0) != {1}:
        raise ValueError("wrong phase or CPU")
    for name, case in plan["cases"].items():
        if base_guest.sha(root / "bin" / name) != case["elf_sha256"] or base_guest.sha(root / case["stdin"]) != case["stdin_sha256"]:
            raise ValueError("different submitted binary or input")
    for name, digest in plan["clients"].items():
        if base_guest.sha(root / name) != digest:
            raise ValueError("different collector")
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    host = dict(phase=phase, cpus=[1], boot_sha256=hashlib.sha256(boot.encode()).hexdigest(),
                plan_sha256=base_guest.sha(root / "plan.json"), before=reuse_guest.ticks())
    with (out / "trials.jsonl").open("x") as stream:
        for index, (arm, name) in enumerate(base_guest.schedule(plan, phase)):
            if arm == "latency":
                row = base_guest.trial(index, name, arm, plan["cases"][name], plan["protocol"]["modes"][arm])
            else:
                row = reuse_guest.trial(index, arm, name, plan)
            stream.write(json.dumps(row) + "\n")
            stream.flush()
    host["after"] = reuse_guest.ticks()
    (out / "platform.json").write_text(json.dumps(host) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
