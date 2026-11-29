"""Record address classes on the exact trusted successor programs and inputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(name, expected):
    data = (ROOT / name).read_bytes()
    if digest(data) != expected:
        raise ValueError(f"artifact mismatch: {name}")
    return data


def main():
    policy = json.loads((ROOT / "protocol.json").read_bytes())
    output = ROOT / "output"
    samples = output / "samples"
    samples.mkdir(parents=True)
    allowed = sorted(os.sched_getaffinity(0))
    siblings = Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip()
    if allowed != [1] or siblings != "1":
        raise ValueError("guest requires CPU 1 with SMT disabled")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    platform = dict(affinity=allowed, siblings=siblings, boot_sha256=digest(boot.encode()))
    (output / "platform.json").write_text(json.dumps(platform) + "\n")
    for name, sha in policy["tools"].items():
        checked(name, sha)
    for solver, sha in policy["solvers"].items():
        checked("bin/" + solver, sha)
    inputs = {k: checked("inputs/" + k, v["stdin"]) for k, v in policy["inputs"].items()}
    pairs = [(k, s) for k in inputs for s in policy["solvers"]]
    with (output / "trials.jsonl").open("x") as log:
        for rep in range(policy["repetitions"]):
            for case, solver in (pairs if rep != 1 else reversed(pairs)):
                name = f"{case}-{solver}-{rep}.json"
                command = [ROOT / "sdk/bin64/drrun", "-quiet", "-root", ROOT / "sdk",
                           "-c", ROOT / "libaccess_sample.so", "-out", samples / name,
                           "--", ROOT / "bin" / solver]
                with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) as target:
                    affinity = os.sched_getaffinity(target.pid)
                    try:
                        stdout, stderr = target.communicate(inputs[case], timeout=60)
                    except subprocess.TimeoutExpired:
                        target.kill()
                        target.communicate()
                        raise
                    if target.returncode or affinity != {1}:
                        raise RuntimeError(f"{name}: exit {target.returncode}, affinity {affinity}: {stderr[:500]!r}")
                raw = json.loads((samples / name).read_bytes())
                if raw["pid"] != target.pid or digest(stdout) != policy["inputs"][case]["stdout"]:
                    raise ValueError(f"different process or output: {name}")
                row = dict(input=case, solver=solver, rep=rep, cpu=1, pid=target.pid,
                           elf_sha256=policy["solvers"][solver], stdin_sha256=digest(inputs[case]),
                           stdout_sha256=digest(stdout))
                log.write(json.dumps(row) + "\n")
                log.flush()


if __name__ == "__main__":
    main()
