"""Run native, ordinary and joint store-address measurements under the pinned guest shell."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys

from base_guest import OUT, ROOT, schedule, sha


def trial(index, arm, name, plan):
    case = plan["cases"][name]
    slot = ROOT / "slot"
    records = slot / "records"
    records.mkdir(parents=True)
    binary = ROOT / "bin" / name
    command = [binary]
    if arm != "native":
        command = [ROOT / "dynamorio/bin64/drrun", "-root", ROOT / "dynamorio", "-quiet",
                   "-client", ROOT / "probe.so", "00000000", f"-outdir {records} -cpuid_profile x86-64-v2 -rep_bytes"]
        if arm == "joint":
            command.extend(["-client", ROOT / "reuse.so", "00000001", f"-out {slot}/reuse.json"])
        command.extend(["-follow_children", "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M", "--", binary])
    with (ROOT / case["stdin"]).open("rb") as inp, (slot / "out").open("wb") as out, (slot / "err").open("wb") as err:
        with subprocess.Popen(command, stdin=inp, stdout=out, stderr=err,
                              env={"PATH": os.defpath, "LC_ALL": "C", "DYNAMORIO_CONFIGDIR": str(slot)}) as child:
            pid, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
    if sha(slot / "out") != case["expected_sha256"] or child.returncode:
        raise ValueError(f"wrong answer or exit on {arm}/{name}")
    if arm != "native":
        records.rename(OUT / f"records-{index:03d}")
        (slot / "err").rename(OUT / f"probe-{index:03d}.txt")
    elif (slot / "err").stat().st_size:
        raise ValueError("unexpected native stderr")
    if arm == "joint":
        (slot / "reuse.json").rename(OUT / f"reuse-{index:03d}.json")
    shutil.rmtree(slot)
    return dict(index=index, case=name, arm=arm, pid=pid, exit_code=child.returncode, stdout_sha256=case["expected_sha256"],
                user_us=round(usage.ru_utime * 1e6), system_us=round(usage.ru_stime * 1e6))


def ticks():
    return next(row for row in Path("/proc/stat").read_text().splitlines() if row.startswith("cpu1 "))


def main(phase):
    plan = json.loads((ROOT / "plan.json").read_bytes())
    if phase not in ("primary", "repeat") or os.sched_getaffinity(0) != {1}:
        raise ValueError("incorrect CPU affinity or phase")
    for name, case in plan["cases"].items():
        if sha(ROOT / "bin" / name) != case["elf_sha256"] or sha(ROOT / case["stdin"]) != case["stdin_sha256"]:
            raise ValueError("changed submission/input")
    for name, h in plan["clients"].items():
        if sha(ROOT / name) != h:
            raise ValueError("changed diagnostic")
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    host = dict(phase=phase, cpus=[1], boot_sha256=hashlib.sha256(boot.encode()).hexdigest(), before=ticks(),
                plan_sha256=sha(ROOT / "plan.json"))
    with (OUT / "trials.jsonl").open("x") as stream:
        for index, (arm, name) in enumerate(schedule(plan, phase)):
            stream.write(json.dumps(trial(index, arm, name, plan)) + "\n")
            stream.flush()
    host["after"] = ticks()
    (OUT / "platform.json").write_text(json.dumps(host) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
