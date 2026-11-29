"""Run complete child processes on one pinned CPU and capture each child's own rusage."""
from itertools import permutations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parent
ARMS = ("native", "dynamorio", "sampled")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    plan = json.loads((ROOT/"protocol.json").read_bytes())
    fixtures = json.loads((ROOT/"fixtures.json").read_bytes())
    output = ROOT/"output"
    samples = output/"samples"
    samples.mkdir(parents=True)
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    siblings = Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip()
    if os.sched_getaffinity(0) != {1} or siblings != "1":
        raise ValueError("requires CPU 1 with SMT disabled")
    (output/"platform.json").write_text(json.dumps(dict(boot_sha256=sha(boot.encode()), affinity=[1], siblings=siblings))+"\n")
    pairs = [(k, "walk"+str(lanes)) for k in plan["inputs"] for lanes in plan["lanes"]]
    with (output/"trials.jsonl").open("x") as rows:
        for rep, arms in enumerate(permutations(ARMS)):
            for case, solver in (pairs if rep % 2 == 0 else reversed(pairs)):
                elf = ROOT/"bin"/solver
                stdin = ROOT/"inputs"/case
                if sha(stdin.read_bytes()) != fixtures[case]["stdin"]:
                    raise ValueError("wrong input")
                for arm in arms:
                    command = [elf]
                    sample = samples/f"{case}-{solver}-{rep}.json"
                    if arm != "native":
                        options = ["-c", ROOT/"libaccess_sample.so", "-out", sample] if arm == "sampled" else []
                        command = [ROOT/"sdk/bin64/drrun", "-quiet", "-root", ROOT/"sdk", *options, "--", elf]
                    with stdin.open("rb") as data, (output/"stdout.tmp").open("w+b") as stdout:
                        begin = time.monotonic_ns()
                        with subprocess.Popen(command, stdin=data, stdout=stdout) as child:
                            affinity = sorted(os.sched_getaffinity(child.pid))
                            pid, status, usage = os.wait4(child.pid, 0)
                            child.returncode = os.waitstatus_to_exitcode(status)
                        elapsed = time.monotonic_ns() - begin
                        stdout.seek(0)
                        actual = sha(stdout.read())
                    if affinity != [1] or child.returncode != 0 or actual != fixtures[case]["stdout"]:
                        raise ValueError(f"invalid child or output: {case} {solver} {arm}")
                    if arm == "sampled" and json.loads(sample.read_bytes())["pid"] != pid:
                        raise ValueError("different sampled process")
                    row = dict(input=case, solver=solver, rep=rep, arm=arm, pid=pid, cpu=1, stdout_sha256=actual,
                               elf_sha256=sha(elf.read_bytes()), cpu_us=round((usage.ru_utime+usage.ru_stime)*1e6),
                               elapsed_ns=elapsed)
                    rows.write(json.dumps(row)+"\n")
                    rows.flush()
    (output/"stdout.tmp").unlink()


if __name__ == "__main__":
    main()
