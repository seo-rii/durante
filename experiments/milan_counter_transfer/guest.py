"""Run the registered ordinary programs with both intact bundles at identical paths."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import tarfile
import time


def sha(data):
    return hashlib.sha256(data).hexdigest()


def schedule(proto):
    cells = list(itertools.product(proto["targets"], proto["sizes"], proto["modes"]))
    for target, size in itertools.product(proto["targets"], proto["sizes"]):
        yield -1, target, size, "native", "native"
    for rep in range(proto["repetitions"]):
        for i, (target, size, mode) in enumerate(cells):
            for arm in (("base", "candidate") if (rep + i) % 2 == 0 else ("candidate", "base")):
                yield rep, target, size, mode, arm


def main():
    root = Path(__file__).resolve().parent
    proto = json.loads((root / "protocol.json").read_bytes())
    cases = json.loads((root / "cases.json").read_bytes())
    output = root / "output"
    output.mkdir()
    assert root == Path(proto["platform"]["path"]) and sorted(os.sched_getaffinity(0)) == [1]
    cpu = Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip()
    assert cpu == "1"
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C", "HOME": str(root / "home")}
    (root / "home").mkdir()
    resource.setrlimit(resource.RLIMIT_STACK, (-1, -1))
    pool = root / "pool"
    pool.mkdir()
    for arm, info in proto["arms"].items():
        bundle = root / (arm + ".tar.gz")
        assert sha(bundle.read_bytes()) == info["bundle_sha256"]
        with tarfile.open(bundle) as source:
            source.extractall(pool / arm, filter="data")
    platform = dict(boot_sha256=sha(boot.encode()), affinity=sorted(os.sched_getaffinity(0)), siblings=cpu,
                    kernel=os.uname().release, glibc=os.confstr("CS_GNU_LIBC_VERSION"), path=str(root),
                    stack_limits=resource.getrlimit(resource.RLIMIT_STACK), aslr_test=subprocess.check_output(
                        ["setarch", "x86_64", "-R", "cat", "/proc/self/personality"], text=True, env=env).strip())
    assert int(platform["aslr_test"], 16) & 0x40000
    (output / "platform.json").write_text(json.dumps(platform) + "\n")
    active = root / "active"
    installed = None
    report = root / "report.json"
    records = root / "records"
    with (output / "trials.jsonl").open("x") as log:
        for rep, name, size, mode, arm in schedule(proto):
            case = cases[name][size]
            command = ["setarch", "x86_64", "-R"]
            if arm != "native":
                if installed != arm:
                    if installed is not None:
                        active.rename(pool / installed)
                    (pool / arm).rename(active)
                    installed = arm
                command += [str(active / "bin/durante"), "run", "--drrun", str(active / "sdk/bin64/drrun"),
                            "--client", str(active / "lib/libdurante.so"), "--cpuid-profile", "x86-64-v2",
                            "--report", str(report), "--records-dir", str(records), "--timeout-ms", "120000"]
                if mode == "latency":
                    command.append("--latency-bound")
                command.append("--")
            command.append(str(root / "targets" / name))
            with (root / case["input"]).open("rb") as stdin:
                t = time.monotonic_ns()
                begin = resource.getrusage(resource.RUSAGE_CHILDREN)
                done = subprocess.run(command, env=env, stdin=stdin, capture_output=True, timeout=150)
                end = resource.getrusage(resource.RUSAGE_CHILDREN)
                elapsed = time.monotonic_ns() - t
            row = dict(rep=rep, target=name, size=size, mode=mode, arm=arm, exit=done.returncode,
                       stdout_sha256=sha(done.stdout), stderr=done.stderr.decode(errors="replace")[:600],
                       elapsed_ns=elapsed, child_cpu_ns=round(1e9 * (end.ru_utime - begin.ru_utime + end.ru_stime - begin.ru_stime)))
            if report.exists():
                row["report"] = json.loads(report.read_bytes())
                report.unlink()
            log.write(json.dumps(row) + "\n")
            log.flush()
            if records.exists():
                shutil.rmtree(records)
            if done.returncode or row["stdout_sha256"] != case["stdout_sha256"] or (arm != "native" and "report" not in row):
                raise RuntimeError("ordinary trial failed: " + str((rep, name, size, mode, arm, row["stderr"])))


if __name__ == "__main__":
    main()
