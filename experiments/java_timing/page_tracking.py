"""Measure two ordinary OpenJDK programs with page and region tracking in one SDK."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import resource
import shutil
from statistics import median
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests/contest"))
import problems

ORDER = ("native", "page", "region", "region", "page", "page", "region")
CASES = {
    "bfs_grid": (problems.gen_bfs_grid, dict(h=256, w=256), problems.ref_bfs_grid),
    "dijkstra": (problems.gen_dijkstra, dict(n=15_000, m=45_000), problems.ref_dijkstra),
}
FLAGS = ["-Xmx256m", "-Xss16384k", "-XX:MaxDirectMemorySize=16m", "-XX:MaxMetaspaceSize=64m",
         "-Dfile.encoding=UTF-8", "-XX:+UseSerialGC", "-DONLINE_JUDGE=1", "-XX:ActiveProcessorCount=2"]


def case_input(name):
    generate, params, solve = CASES[name]
    data = generate(random.Random("page-granular-" + name), **params)
    return data, solve(data).encode()


def validate(samples):
    if len(samples) != len(CASES) * len(ORDER):
        raise ValueError("incomplete Java timing panel")
    result = {}
    for index, name in enumerate(CASES):
        data, expected = case_input(name)
        rows = samples[index * len(ORDER):(index + 1) * len(ORDER)]
        for row, mode in zip(rows, ORDER, strict=True):
            if (row["case"] != name or row["mode"] != mode or row["exit_code"] != 0
                    or type(row["cpu_us"]) is not int or row["cpu_us"] <= 0
                    or row["input_sha256"] != sha256(data).hexdigest()
                    or row["stdout_sha256"] != sha256(expected).hexdigest()):
                raise ValueError("different workload, ordering, answer or process outcome")
            if mode != "native":
                end = row["end"]
                if (end["event"] != "end" or end["valid"] is not True or end["app_exit_code"] != 0
                        or end["threads_complete"] is not True or end["app_exit_seen"] is not True
                        or end["accounting_error"] is not False or type(end["instructions"]) is not int
                        or end["instructions"] <= 0):
                    raise ValueError("invalid instrumentation report")
        result[name] = {mode: median(r["cpu_us"] for r in rows if r["mode"] == mode)
                        for mode in ("native", "region", "page")}
    return result


def cpu_seconds():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def measure(sdk, client):
    cpus = sorted(os.sched_getaffinity(0))[:2]
    if len(cpus) != 2:
        raise ValueError("benchmark requires two available CPUs")
    os.sched_setaffinity(0, cpus)
    release = sdk / "lib64/release/libdynamorio.so"
    java = shutil.which("java")
    rows = []
    with tempfile.TemporaryDirectory(prefix="durante-java-pages-") as tmp:
        for name in CASES:
            work = Path(tmp) / name
            work.mkdir()
            data, expected = case_input(name)
            subprocess.run(["javac", "-d", work, ROOT / "tests/contest" / name / "Main.java"], check=True)
            program = [java, *FLAGS, "-cp", work, "Main"]
            for i, mode in enumerate(ORDER):
                cmd = program
                if mode != "native":
                    output = work / str(i)
                    output.mkdir(mode=0o700)
                    cmd = [sdk / "bin64/drrun", "-quiet", "-follow_children", "-disable_traces",
                           "-vm_size", "32M", "-vmheap_size", "32M"]
                    if mode == "region":
                        cmd.append("-no_page_granular_writable_code")
                    cmd.extend(["-c", client, "-outdir", output, "-rep_bytes", "--", *program])
                start = cpu_seconds()
                proc = subprocess.run(cmd, input=data, capture_output=True, timeout=160, check=True)
                cpu_us = round((cpu_seconds() - start) * 1_000_000)
                if proc.stdout != expected:
                    raise ValueError(f"wrong stdout for {name} in {mode} mode")
                row = dict(case=name, mode=mode, cpu_us=cpu_us, exit_code=proc.returncode,
                           input_sha256=sha256(data).hexdigest(), stdout_sha256=sha256(proc.stdout).hexdigest())
                if mode != "native":
                    receipt, = output.glob("*.jsonl")
                    row["end"] = json.loads(receipt.read_bytes().splitlines()[-1])
                rows.append(row)
    validate(rows)
    return dict(cpus=cpus, java_version=subprocess.check_output([java, "-version"], stderr=subprocess.STDOUT,
                                                                text=True).splitlines()[0],
                java_flags=FLAGS, client_sha256=sha256(client.read_bytes()).hexdigest(),
                runtime_sha256=sha256(release.read_bytes()).hexdigest(),
                sdk_inputs=json.loads((sdk / ".durante-runtime.json").read_bytes())["inputs"], samples=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sdk", type=Path)
    cli.add_argument("--client", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if any((args.sdk, args.client, args.output)):
        if not all((args.sdk, args.client, args.output)):
            cli.error("a fresh measurement requires --sdk, --client and --output")
        data = measure(args.sdk.resolve(), args.client.resolve())
        args.output.write_text(json.dumps(data, indent=2) + "\n")
    else:
        data = json.loads((HERE / "evidence/page-tracking.json").read_bytes())
    for name, times in validate(data["samples"]).items():
        print(name, times, f"{times['region'] / times['page']:.2f}x")
