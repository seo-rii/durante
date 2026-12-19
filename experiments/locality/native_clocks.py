"""Pair the worker and three native wait4 boundaries on trusted registered inputs.

The same compiler outputs and stdin feed every arm. Only capture_long.sh
launches the helper, which receives an ordering token on stdin and executes
the matching native packet from its own read-only registration. Direct runs
use the small C timer for fixed first-party fixtures, never submissions.
"""
import argparse
from collections import defaultdict
import gzip
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from . import crossover_replay as crossover, default_model as model, long_worker as worker
from . import observations, revision, transfer_replay as transfer, worker_inputs, worker_replay
from collect import require, uint


ARCHIVE = model.HERE / "native-clocks.json.gz"
TIMER = "f4e696c26f28ea80e69606b701d9d092dada1cb67fbc7419ffba204e94dd45f1"
ARMS = ("worker", "direct", "fixed", "setarch")


def schedule(index):
    """Each arm runs once per position and follows each other arm once within a round."""
    for turn in range(4):
        for offset in (0, 1, 3, 2):
            yield turn, ARMS[(turn + index + offset) % 4]


def registered():
    return [r for panel, rows, _ in transfer.registered() if panel in transfer.THIRD for r in rows]


def commands(timer, usage, executable, setarch):
    # Put setarch outside or inside the C timer's child interval.
    prefix = [timer, usage, "5000"]
    disable = [setarch, "-R"]
    return dict(direct=[*prefix, executable], fixed=[*disable, *prefix, executable],
                setarch=[*prefix, *disable, executable])


def direct_receipt(run, path, index, turn, arm):
    if run.returncode:
        # Preserve the timer's own diagnostics before its temporary directory goes away.
        # The child's streams and unknown report fields must stay out of the error.
        try:
            report = model.decode_report(path.read_bytes())
        except (OSError, ValueError):
            report = None
        fields = ("timed_out", "exit_code", "error", "wall_ns")
        detail = " ".join(f"{k}={report[k]}" for k in fields
                          if isinstance(report, dict) and type(report.get(k)) in (bool, int))
        raise ValueError(f"direct timer failed index={index} turn={turn} arm={arm} "
                         f"status={run.returncode} {detail or 'unavailable'}")
    require(not run.stderr, "unexpected direct stderr")
    return dict(stdout_sha256=worker.digest(run.stdout), usage=model.decode_report(path.read_bytes()))


def capture(requests, command):
    from experiments.overhead import CHILD_ENV
    source = model.HERE.parent / "overhead_timer.c"
    disable = Path(shutil.which("setarch")).resolve()
    require(worker.digest(source.read_bytes()) == TIMER, "different clock helper")
    require(len(os.sched_getaffinity(0)) == 1 and not int(Path("/proc/self/personality").read_text(), 16) & 0x40000,
            "expected a single CPU and normal ASLR")
    worker_inputs.check_requests(requests, count=transfer.COUNT, expected=transfer.REQUESTS)
    specs = registered()
    rows, hashes = [], []
    with TemporaryDirectory() as tmp:
        timer, exe, usage = (Path(tmp) / x for x in ("timer", "Main", "usage"))
        subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", source, "-o", timer], check=True)
        tools = {key: worker.digest(path.read_bytes()) for key, path in (("timer", timer), ("setarch", disable))}
        programs = commands(timer, usage, exe, disable)
        with gzip.open(requests, "rb") as source_file, subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as bridge:
            meta = model.decode_report(bridge.stdout.readline())
            require({meta["cpu"]} == os.sched_getaffinity(0) and meta["kernel"] == os.uname().release,
                    "different worker placement")
            for index, line in enumerate(source_file):
                require(line.endswith(b"\n"), "truncated packet")
                hashes.append(worker.digest(line[:-1]))
                if index < worker.CROSSOVER_START:
                    continue
                spec = specs[index - worker.CROSSOVER_START]
                _, binary, stdin = worker_inputs.checked_packet(spec, model.decode_report(line))
                exe.write_bytes(binary)
                exe.chmod(0o700)
                trials = []
                with (Path(tmp) / "stdin").open("w+b") as input_file:
                    input_file.write(stdin)
                    for turn, arm in schedule(index):
                        if arm == "worker":
                            bridge.stdin.write(f"{index} {turn}\n".encode())
                            bridge.stdin.flush()
                            receipt = model.decode_report(bridge.stdout.readline())
                        else:
                            input_file.seek(0)
                            run = subprocess.run(programs[arm], stdin=input_file, capture_output=True,
                                                 timeout=10, env=CHILD_ENV, cwd=tmp)
                            receipt = direct_receipt(run, usage, index, turn, arm)
                            usage.unlink()
                        require(receipt["stdout_sha256"] == spec["expected_sha256"], "wrong output")
                        trials.append(dict(arm=arm, turn=turn, receipt=receipt))
                rows.append(dict(case=spec["case"], trials=trials))
            bridge.stdin.close()
            require(not bridge.stdout.readline() and bridge.wait(timeout=30) == 0, "unfinished clock bridge")
    require(model.fingerprint(hashes) == transfer.REQUESTS, "changed registration")
    return dict(meta=meta, tools=tools, timer_source=TIMER, rows=rows)


def direct_ns(receipt):
    usage = receipt["usage"]
    require(set(receipt) == {"stdout_sha256", "usage"}
            and set(usage) == {"schema", "pid", "reaped", "timed_out", "exit_code", "error", "wall_ns",
                               "user_us", "system_us", "peak_rss_kib"}
            and uint(usage["schema"], "schema") == 1 and uint(usage["pid"], "pid") > 0
            and usage["reaped"] is True and usage["timed_out"] is False
            and uint(usage["exit_code"], "exit") == uint(usage["error"], "error") == 0
            and uint(usage["wall_ns"], "wall time") > 0 and uint(usage["peak_rss_kib"], "rss") > 0,
            "invalid direct receipt")
    ns = (uint(usage["user_us"], "user time") + uint(usage["system_us"], "system time")) * 1000
    require(ns > 0, "empty direct CPU time")
    return ns


def readings(index, spec, row, seen):
    require(set(row) == {"case", "trials"} and row["case"] == spec["case"], "wrong clock case")
    samples, requests = defaultdict(list), set()
    for (turn, arm), trial in zip(schedule(index), row["trials"], strict=True):
        require(set(trial) == {"arm", "turn", "receipt"} and trial["arm"] == arm
                and uint(trial["turn"], "turn") == turn, "wrong clock order")
        receipt = trial["receipt"]
        require(receipt["stdout_sha256"] == spec["expected_sha256"], "wrong clock answer")
        if arm == "worker":
            raw = receipt["result"]
            token = receipt["sse_sha256"]
            require(set(receipt) == {"stdout_sha256", "result", "sse_sha256", "request_sha256"}
                    and worker.valid_digest(token) and token not in seen and not raw.get("stderr")
                    and not ({"stdout", "work_measurement_observation"} & raw.keys()), "invalid native response")
            seen.add(token)
            requests.add(receipt["request_sha256"])
            _, ns, _ = observations.cpu_sample(raw)
            worker.receipt(dict(case=spec["case"], expected_stdout=spec["expected_sha256"]), arm, worker.LIMIT,
                           dict(raw, stdout=receipt["stdout_sha256"]))
        else:
            ns = direct_ns(receipt)
        samples[arm].append(ns)
    require(len(requests) == 1, "different worker clock requests")
    return requests.pop(), {arm: median(data) for arm, data in samples.items()}


def compare(rows):
    def pair(a, b):
        ratios = [row[a] / row[b] for row in rows]
        return dict(median_ratio=median(ratios), slower=sum(x > 1 for x in ratios),
                    median_delta_ms=median(row[a] - row[b] for row in rows) / 1e6,
                    within_30pct=sum(10 * abs(row[a] - row[b]) <= 3 * row[b] for row in rows))
    return dict(n=len(rows), worker_over_direct=pair("worker", "direct"),
                fixed_over_direct=pair("fixed", "direct"), setarch_over_fixed=pair("setarch", "fixed"),
                matched_over_milan=pair("matched", "milan"), matched_over_repeat=pair("matched", "repeat"),
                worker_over_milan=pair("worker", "milan"))


def score(data):
    require(set(data) == {"meta", "tools", "timer_source", "rows"} and data["timer_source"] == TIMER
            and set(data["tools"]) == {"timer", "setarch"}
            and all(worker.valid_digest(v) for v in data["tools"].values()), "different clock tools")
    specs = registered()
    seen, requests, groups = set(), [], defaultdict(list)
    for index, (spec, row) in enumerate(zip(specs, data["rows"], strict=True), worker.CROSSOVER_START):
        body, times = readings(index, spec, row, seen)
        requests.append(dict(request_sha256=body))
        # Hold both the launch boundary and membership fixed by the original
        # registration. Neither a local timing nor an estimate selects them.
        boundary = transfer.launch_boundary(spec)
        require(boundary is not None, "unknown native launch boundary")
        matched = "setarch" if boundary == "wait4 with setarch" else "fixed"
        times.update(matched=times[matched], milan=median(spec["gce_samples_ns"]),
                     repeat=median(spec["peer_samples_ns"]))
        groups["all"].append(times)
        groups[boundary].append(times)
        groups["below_10ms" if times["milan"] < 10_000_000 else "at_least_10ms"].append(times)
    worker_replay.check_header(dict(meta=data["meta"], rows=requests),
                               count=worker.CROSSOVER_COUNT, requests=crossover.NATIVE)
    return dict(authority="diagnostic_only", host=data["meta"], launches=16 * len(specs),
                **{key: compare(rows) for key, rows in groups.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--capture", type=Path, help="verified requests from capture_long.sh")
    parser.add_argument("worker", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.capture:
        if args.archive.exists() or args.worker[:4] != ["--", "docker", "run", "-i"]:
            parser.error("use capture_long.sh with a new output directory")
        data = capture(args.capture, args.worker[1:])
    else:
        if args.worker:
            parser.error("unexpected arguments")
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
