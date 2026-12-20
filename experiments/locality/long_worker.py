"""A local Aonohako crossover on 24 inputs, with four more toolchains on eight.

Run --capture only in the dedicated offline worker container described in
README.md. Replay and --pack run on the host and never start the server.
"""
import argparse
import base64
from functools import cache
import gzip
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import socket
from statistics import median
import subprocess
import time

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "long-worker.json.gz"
REPEAT = HERE / "long-repeat.json.gz"
OTHER_CORE = (HERE / "long-cpu1.json.gz", HERE / "long-cpu1-repeat.json.gz")
LANGUAGES = {"CPP20": "long.cpp", "RUST2024": "long.rs"}
TOOLCHAINS = {"C17": "languages/counters.c", "FORTRAN2018": "languages/counters.f90",
              "PASCAL": "languages/counters.pas", "GO": "languages/counters.go"}
# (stdin size, exact unsigned output). Matrix multiplication changes the
# order of two loops while keeping the matrices and the checksum identical.
MATRIX = [(320, 633128505), (479, 3242019806), (512, 444684045), (672, 198444257)]
TASKS = (
    ("queens", [(12, 14200), (13, 73712), (14, 365596), (15, 2279184)]),
    ("sieve", [(8_000_000, 539777), (16_000_000, 1031130), (28_000_000, 1741430), (48_000_000, 2888144)]),
    ("row", MATRIX),
    ("column", MATRIX),
    ("zeta", [(20, 2961290616), (22, 2776161040), (23, 1748877325), (24, 1025293552)]),
    ("partition", [(65_000, 2252131992), (142_000, 3822613238), (240_000, 2966750995), (376_000, 2509586280)]),
)
AC, TLE = "Accepted", "Time Limit Exceeded"
LIMIT = 20_000
READINGS, REPEATS = 7, 3


def check(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def valid_digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def cases(*, toolchains=False):
    tasks = TASKS[:2] if toolchains else TASKS
    languages = TOOLCHAINS if toolchains else LANGUAGES
    return [dict(case=f"{name}-{size}-{language}", problem=name, language=language,
                 stdin=f"{number} {size}\n", expected_stdout=f"{answer}\n")
            for number, (name, inputs) in enumerate(tasks)
            for size, answer in inputs for language in languages]


def schedule(panel, samples, *, toolchains=False):
    # Each language gets equal metered runs at each of the eight positions.
    # Native CPU alone determines the deadlines. None of the actual deadline
    # responses can change a prediction, a reference reading or a limit.
    width = len(TOOLCHAINS) if toolchains else len(LANGUAGES)
    for trial in range(READINGS + 1):
        for i, case in enumerate(panel):
            turn = (i // width + (i % width) * ((READINGS + 1) // width)) % (READINGS + 1)
            yield case, "metered" if trial == turn else "native", LIMIT
    if toolchains:
        return
    for trial in range(2 * REPEATS):
        for i, case in enumerate(panel):
            cpu = median(samples[case["case"]])
            low = max(1, 9 * cpu // 10_000_000)
            high = -(-(11 * cpu) // 10_000_000)
            check(0 < low < high < LIMIT, "invalid reference limits")
            if (trial + i) % 2:
                yield case, "loose", high
            else:
                yield case, "tight", low


def request(case, encoded, meter, limit, *, output_bytes=4096):
    body = dict(problem_id="native-long", entry_point="Main", lang=case["language"], stdin=case["stdin"],
                binaries=[dict(name="Main", data_b64=encoded)], emit_logs=True,
                expected_stdout=case["expected_stdout"], capture_limits=dict(stdout_bytes=output_bytes),
                limits=dict(time_ms=limit, memory_mb=1536, wall_time_ms=60000, output_bytes=output_bytes))
    if meter:
        body["work_measurement"] = True
    return canonical(body)


def execute(body):
    conn = http.client.HTTPConnection("127.0.0.1", 8180, timeout=140)
    try:
        conn.request("POST", "/execute", body=body, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        check(response.status == 200, f"unexpected HTTP {response.status}")
        raw = response.read()
    finally:
        conn.close()
    results, chunks = [], []
    for event in raw.split(b"\n\n"):
        if not event.startswith((b"event: result\n", b"event: log\n")):
            continue
        data = json.loads(b"\n".join(line[6:] for line in event.splitlines() if line.startswith(b"data: ")))
        if event.startswith(b"event: result\n"):
            results.append(data)
        elif data.get("stream") == "stdout":
            chunks.append(data["chunk"])
    result, = results
    if chunks:
        stdout = "".join(chunks)
        check(result.setdefault("stdout", stdout) == stdout, "conflicting stdout")
    return digest(raw), result


def receipt(case, arm, limit, result, *, toolchains=False):
    """Audit worker accounting, the output oracle and the reason for TLE."""
    check(type(limit) is int and 0 < limit <= LIMIT
          and ("work_measurement" in result) == (arm == "metered")
          and not ({"work_measurement_execution", "cpu_time_normalization"} & result.keys())
          and not result.get("stdout_truncated"), "unexpected worker configuration")
    cpu = result.get("cpu_accounting")
    check(isinstance(cpu, dict), f"no CPU accounting for {case['case']}/{arm}: {result.get('status')}")
    peak = cpu["process_clock_peak_ns"]
    target = cpu["wait_target_ns"]
    ns = result["cpu_time_ns"]
    check(all(type(n) is int and 0 <= n < 2**64 for n in (
        peak, target, ns, cpu["wait_user_ns"], cpu["wait_system_ns"], cpu["rusage_baseline_ns"],
        cpu["process_clock_baseline_ns"]))
          and target == cpu["wait_user_ns"] + cpu["wait_system_ns"] - cpu["rusage_baseline_ns"]
          and cpu["selected_source"] == ("wait_rusage" if target > peak else "process_clock")
          and type(result["cpu_time_ms"]) is int and result["cpu_time_ms"] == -(-ns // 1_000_000)
          and ns == max(target, peak) > 0, "invalid CPU accounting")
    if result["status"] == AC:
        check(type(result.get("exit_code")) is int and result["exit_code"] == 0
              and result.get("stdout") == case["expected_stdout"]
              and result["verdict_source"] == "stdout" and ns <= limit * 1_000_000, "wrong accepted result")
    elif toolchains and arm == "metered" and result["status"] == "Runtime Error":
        # The worker can return the correct stdout before the engine
        # fails to stop surviving threads at exit. Retain this row as
        # unavailable. No work count or time estimate may be reused.
        report = result["work_measurement"]
        stderr = result.get("stderr")
        check(type(result.get("exit_code")) is int and result["exit_code"] == 40
              and result.get("verdict_source") == "exit_code" and ns <= limit * 1_000_000
              and result.get("stderr_truncated", False) is False and isinstance(stderr, str)
              and re.fullmatch(r"<Application [^\r\n]+ \([0-9]+\)\. "
                               r"Failed to synchronize with all threads when detaching\.>\n", stderr)
              and result.get("stdout") == case["expected_stdout"]
              and isinstance(report, dict) and report.get("complete") is False and report.get("quality") == "incomplete"
              and report.get("reason") == "process has no completed final image"
              and "instructions" not in report, "unexpected metered failure")
    else:
        check(arm in ("tight", "loose", "fixed") and result["status"] == TLE
              and result["verdict_source"] in ("cpu_time", "cpu_time_final")
              and (peak > limit * 1_000_000) == (result["verdict_source"] == "cpu_time")
              and ns > limit * 1_000_000, f"unexpected outcome for {case['case']}/{arm}: {result['status']}")
    return ns


def close_plan(n):
    """Each input appears at each position twice with opposite execution order."""
    for turn in range(2 * n):
        for position in range(n):
            index = (position + turn) % n
            first = (position + turn // n) % 2 == 0
            for automatic in (first, not first):
                yield index, automatic


def close_requests(body):
    request = json.loads(body)
    check(request.pop("work_measurement") is True, "expected an explicit measurement request")
    return body, canonical(request)


def replay_alternating(bodies, cpu):
    """Execute two passes over one verified packet stream, reversing adjacent methods."""
    check(cpu in (0, 2), "unexpected alternating CPU")

    def ordered():
        for first in (0, 2):
            bodies.seek(0)
            it = iter(bodies)
            for left, right in zip(it, it, strict=True):
                yield from ((left, right) if first == cpu else (right, left))

    replay_registered(ordered())


def replay_registered(bodies, *, nonzero=False, automatic=False):
    """One ordinary HTTP execution per pre-verified packet, without local CPU labels."""
    for i, body in enumerate(bodies):
        check(body.endswith(b"\n"), "truncated request")
        body = body[:-1]
        wire, result = execute(body)
        if nonzero:
            outcome = (result.get("status") == "Runtime Error" and result.get("verdict_source") == "exit_code"
                       and type(result.get("exit_code")) is int and result["exit_code"] == 1)
        else:
            outcome = result.get("status") in (AC, "Wrong Answer") and result.get("verdict_source") == "stdout"
        if automatic:
            block = result.get("work_measurement_observation") or {}
            measured = (block.get("state") == "complete" and block.get("output_check") == "native_output"
                        and "work_measurement" not in result)
        else:
            measured = "work_measurement" in result
        check(outcome and not result.get("stdout_truncated") and not result.get("stderr")
              and measured and "work_measurement_execution" not in result,
              f"failed measurement at index {i} ({result.get('status')})")
        output = result.pop("stdout", "")
        row = dict(request_sha256=digest(body), sse_sha256=wire, stdout_sha256=digest(output.encode()), result=result)
        print(canonical(row).decode(), flush=True)


# The last 187 requests in the fixed 239-request transfer registration.
CROSSOVER_START, CROSSOVER_COUNT = 52, 187


def crossover_schedule(index, samples):
    """Rotate the ordinary run across the three positions of a triplet."""
    for triplet in range(3):
        measured = (index + triplet) % 3
        for position in range(3):
            yield ("metered" if position == measured else "native"), LIMIT
    # Choose integer limits once from the six generous native trials.
    # An exact tie passes. A zero millisecond budget is not a legal test.
    check(len(samples) == 6 and all(type(x) is int and x > 0 for x in samples), "invalid crossover samples")
    twice = sum(sorted(samples)[2:4])
    tight = 9 * twice // 20_000_000
    loose = -(-11 * twice // 20_000_000)
    check(0 <= tight < loose < LIMIT, "invalid crossover limits")
    limits = [("tight", tight), ("loose", loose)] if tight else [("loose", loose)]
    for trial in range(3):
        yield from limits[::-1] if (index + trial) % 2 else limits


def native_packets(body):
    """Encode a potentially multi-megabyte ELF and stdin just once per group."""
    raw = json.loads(body)
    check(isinstance(raw, dict) and canonical(raw) == body and raw.pop("work_measurement", None) is True
          and isinstance(raw.get("limits"), dict) and raw["limits"].get("time_ms") == LIMIT,
          "unexpected crossover packet")
    # The canonical request normally ends with this top-level flag. Avoid
    # serializing the binary again. Unknown fields may sort after the flag.
    suffix = b',"work_measurement":true}'
    native = body[:-len(suffix)] + b"}" if body.endswith(suffix) else canonical(raw)
    # Replace the entire limits object at a key boundary. An escaped string
    # cannot match the literal key. Fall back to full serialization if a
    # nested object happens to include the same member.
    field = b'"limits":' + canonical(raw["limits"])
    pieces = native.split(field, 2)

    def at(ms):
        if ms == LIMIT:
            return native
        limits = dict(raw["limits"], time_ms=ms)
        if len(pieces) != 2:
            return canonical(dict(raw, limits=limits))
        return (b'"limits":' + canonical(limits)).join(pieces)

    return at


def crossover_requests(index, body, samples):
    """Leave the binary, stdin, oracle and sandbox configuration unchanged."""
    native = cache(native_packets(body))
    for arm, limit in crossover_schedule(index, samples):
        yield arm, limit, body if arm == "metered" else native(limit)


def timed_request(body, *, request_digest=digest):
    start = time.perf_counter_ns()
    wire, result = execute(body)
    elapsed = time.perf_counter_ns() - start
    output = result.pop("stdout", "")
    row = dict(request_sha256=request_digest(body), sse_sha256=wire,
               stdout_sha256=digest(output.encode()), result=result)
    return row, elapsed


def language_order(reverse):
    """Four native and two metered runs per solver, each centered on the same position."""
    for slot in range(6):
        first = (slot + int(reverse)) % 2
        for which in (first, 1 - first):
            yield which, slot in (1, 4)


def replay_languages(bodies, reverse):
    iterator = iter(bodies)
    for index, lines in enumerate(zip(iterator, iterator, strict=True)):
        check(all(line.endswith(b"\n") for line in lines), "missing paired request")
        modes = [close_requests(line[:-1]) for line in lines]
        for which, metered in language_order(reverse):
            row, elapsed = timed_request(modes[which][0 if metered else 1])
            entry = dict(index=2 * index + which, elapsed_ns=elapsed, metered=metered, receipt=row)
            print(canonical(entry).decode(), flush=True)


def replay_crossover(bodies, *, offset=CROSSOVER_START):
    for index, line in enumerate(bodies):
        if index < offset:
            continue
        check(line.endswith(b"\n"), "truncated request")
        samples, rows = [], []
        # Keep at most four immutable request bodies in this group. Never
        # reuse an execution, response or output hash.
        request_digest = cache(digest)
        for arm, limit, body in crossover_requests(index, line[:-1], samples):
            row, elapsed = timed_request(body, request_digest=request_digest)
            if arm == "native":
                check(row["result"]["status"] == AC, "incomplete crossover reference")
                samples.append(row["result"]["cpu_time_ns"])
            rows.append(dict(arm=arm, limit_ms=limit, elapsed_ns=elapsed, receipt=row))
        print(canonical(dict(index=index, trials=rows)).decode(), flush=True)


FIXED_LIMITS = (2, 4, 8, 16, 32, 64, 128, 256)
SUSTAINED_LIMITS = (16, 32, 64, 128, 256, 512, 1024, 2048)


def fixed_schedule(pair, deadlines=FIXED_LIMITS):
    """Three votes at every absolute limit, always trying both solutions together."""
    check(deadlines in (FIXED_LIMITS, SUSTAINED_LIMITS), "unregistered deadline schedule")
    for turn in range(3):
        for j in range(len(deadlines)):
            i = pair + 3 * turn + (-j if turn == 1 else j)
            # The odd rotation flips the leading solver at each fixed limit
            # on the middle pass. Both positions lead four times per pass.
            first = (pair + j) % 2
            for side in (first, 1 - first):
                yield 2 * pair + side, deadlines[i % len(deadlines)]


def fixed_bodies(lines, deadlines=FIXED_LIMITS):
    """Use the two original packets. Remove the meter and replace only the CPU limit."""
    packets = {}
    for side, line in enumerate(lines):
        check(line.endswith(b"\n"), "unexpected device packet")
        native = native_packets(line[:-1])
        for ms in deadlines:
            packets[side, ms] = native(ms)
    return packets


def replay_pair(pair, lines, deadlines, schedule):
    packets = fixed_bodies(lines, deadlines)
    request_digest = cache(digest)
    trials = []
    for index, ms in schedule:
        row, elapsed = timed_request(packets[index % 2, ms], request_digest=request_digest)
        trials.append(dict(index=index, limit_ms=ms, receipt=row, elapsed_ns=elapsed))
    print(canonical(dict(pair=pair, trials=trials)).decode(), flush=True)


def replay_fixed(bodies, deadlines=FIXED_LIMITS):
    for pair, line in enumerate(bodies):
        replay_pair(pair, (line, next(bodies)), deadlines, fixed_schedule(pair, deadlines))


def check_window_deadlines(deadlines):
    check(isinstance(deadlines, list) and 2 <= len(deadlines) <= 5
          and all(type(ms) is int and 0 < ms <= LIMIT for ms in deadlines)
          and deadlines == sorted(set(deadlines)), "invalid window deadlines")


def window_schedule(pair, deadlines, cpu):
    """Three votes per method and deadline. Reverse both leads on the other CPU."""
    check(type(cpu) is int and cpu in (0, 2) and type(pair) is int and pair >= 0,
          "invalid window pair or CPU")
    check_window_deadlines(deadlines)
    for turn in range(3):
        for j in range(len(deadlines)):
            pos = (pair + turn + j) % len(deadlines)
            if cpu == 2:
                pos = len(deadlines) - 1 - pos
            first = (pair + turn + pos + cpu // 2) % 2
            for side in (first, 1 - first):
                yield 2 * pair + side, deadlines[pos]


def window_pairs(bodies):
    """Rebuild the original meter packets, storing the four binaries once per problem."""
    for header in bodies:
        panel = json.loads(header)
        check(isinstance(panel, dict) and header == canonical(panel) + b"\n" and set(panel) == {"deadlines", "binaries"}
              and isinstance(panel["binaries"], dict) and len(panel["binaries"]) == 4, "invalid window panel")
        check_window_deadlines(panel["deadlines"])
        used = set()
        for line in bodies:
            if line == b"\n":
                break
            pair = json.loads(line)
            check(isinstance(pair, list) and len(pair) == 2 and line == canonical(pair) + b"\n",
                  "invalid window pair")
            lines = []
            for key, case in pair:
                check(key in panel["binaries"] and set(case) == {"language", "stdin", "expected_stdout"},
                      "invalid window request")
                used.add(key)
                body = request(case, panel["binaries"][key], True, LIMIT,
                               output_bytes=max(4096, len(case["expected_stdout"].encode())))
                lines.append(body + b"\n")
            yield panel["deadlines"], lines
        else:
            raise ValueError("truncated window panel")
        check(used == panel["binaries"].keys(), "incomplete window builds")


def replay_windows(bodies, cpu):
    for pair, (deadlines, lines) in enumerate(window_pairs(bodies)):
        replay_pair(pair, lines, deadlines, window_schedule(pair, deadlines, cpu))


def replay_native_clocks(bodies):
    """Accept only order tokens from the host. Always use the registered native body."""
    for index, line in enumerate(bodies):
        if index < CROSSOVER_START:
            continue
        check(line.endswith(b"\n"), "truncated request")
        requests = crossover_requests(index, line[:-1], [])
        body = next(raw for arm, _, raw in requests if arm == "native")
        for turn in range(4):
            check(input() == f"{index} {turn}", "out-of-order native clock trial")
            wire, result = execute(body)
            output = result.pop("stdout", "")
            row = dict(request_sha256=digest(body), sse_sha256=wire,
                       stdout_sha256=digest(output.encode()), result=result)
            print(canonical(row).decode(), flush=True)


def capture(*, toolchains=False, registered=False, crossover=False, native_clocks=False, solver_pairs=False,
            nonzero=False, close=False, languages=None, fixed=None, alternating=False, windows=False):
    # No service address, credentials or worker settings are taken from user input.
    root = Path("/check")
    check(HERE == root and len(os.sched_getaffinity(0)) == 1, "run in the dedicated pinned container")
    registered = (registered or alternating or crossover or native_clocks or solver_pairs or nonzero or close or windows
                  or languages is not None or fixed is not None)
    panel = [] if registered else cases(toolchains=toolchains)
    sources = {} if registered else (TOOLCHAINS if toolchains else LANGUAGES)
    info = {name: digest((root / name).read_bytes()) for name in ("server", *sources, *sources.values())}
    binaries = {lang: base64.b64encode((root / lang).read_bytes()).decode() for lang in sources}
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    meta = dict(sha256=info, kernel=os.uname().release, cpu=min(os.sched_getaffinity(0)), model=model,
                runtime=os.environ["AONOHAKO_DURANTE_RUNTIME_IMAGE"], registration=digest(canonical(panel)))
    if registered:
        check(not int(Path("/proc/self/personality").read_text(), 16) & 0x40000 and
              int(Path("/proc/sys/kernel/randomize_va_space").read_text()) in (1, 2), "expected normal ASLR")
        meta.pop("registration")
        meta["aslr_disabled"] = False
    print(canonical(meta).decode(), flush=True)
    work = Path("/work/worker")
    work.mkdir()
    env = dict(os.environ, PORT="8180", GOMAXPROCS="1", AONOHAKO_DEPLOYMENT_TARGET="dev",
               AONOHAKO_INBOUND_AUTH="none", AONOHAKO_EXECUTION_TRANSPORT="embedded",
               AONOHAKO_SANDBOX_BACKEND="helper", AONOHAKO_MAX_ACTIVE_RUNS="1",
               AONOHAKO_MAX_PRINCIPAL_REQUESTS_PER_MINUTE="0", AONOHAKO_WORK_ROOT=str(work),
               AONOHAKO_WORK_ROOT_MAX_BYTES="268435456", AONOHAKO_CPU_NORMALIZATION="false",
               AONOHAKO_CPU_SHORT_CASE_SAMPLING="false", AONOHAKO_DURANTE_FAMILIES="cpp,native",
               AONOHAKO_DURANTE_DISPATCH_PROFILE="default")
    if close:
        env["AONOHAKO_DURANTE_OBSERVE"] = "true"
        env["AONOHAKO_DURANTE_RESOURCE_POLICY"] = json.dumps(dict(
            max_limits=dict(cpu_time_ms=LIMIT, memory_mb=1536, wall_time_ms=60_000),
            memory_budget_mb=2048, reserved_memory_mb=256))
    samples = {r["case"]: [] for r in panel}
    with subprocess.Popen([root / "server"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as server:
        try:
            for _ in range(100):
                try:
                    with socket.create_connection(("127.0.0.1", 8180), .25):
                        break
                except OSError:
                    check(server.poll() is None, "embedded worker exited during startup")
                    time.sleep(.1)
            else:
                raise TimeoutError("worker startup timeout")
            if registered:
                with gzip.open(root / "requests.jsonl.gz", "rb") as bodies:
                    if close:
                        pairs = [close_requests(line[:-1]) for line in bodies]
                        for index, automatic in close_plan(len(pairs)):
                            replay_registered([pairs[index][automatic] + b"\n"], automatic=automatic)
                    elif alternating:
                        replay_alternating(bodies, meta["cpu"])
                    elif languages is not None:
                        replay_languages(bodies, languages == "reverse")
                    elif fixed:
                        replay_fixed(bodies, fixed)
                    elif windows:
                        replay_windows(bodies, meta["cpu"])
                    elif native_clocks:
                        replay_native_clocks(bodies)
                    elif crossover or solver_pairs:
                        replay_crossover(bodies, offset=0 if solver_pairs else CROSSOVER_START)
                    else:
                        replay_registered(bodies, nonzero=nonzero)
            for case, arm, limit in schedule(panel, samples, toolchains=toolchains):
                body = request(case, binaries[case["language"]], arm == "metered", limit)
                wire, result = execute(body)
                row = dict(case=case["case"], arm=arm, limit_ms=limit, request_sha256=digest(body),
                           sse_sha256=wire, result=result)
                print(canonical(row).decode(), flush=True)
                ns = receipt(case, arm, limit, result, toolchains=toolchains)
                if arm == "native":
                    samples[case["case"]].append(ns)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    server.kill()
    check(server.returncode == 0, "unclean shutdown")


def checked_trials(data, panel, samples, binaries, *, toolchains=False):
    languages = TOOLCHAINS if toolchains else LANGUAGES
    meta = data["meta"]
    check(type(meta.get("cpu")) is int and meta["cpu"] >= 0
          and all(isinstance(meta.get(k), str) and meta[k] for k in ("kernel", "model", "runtime"))
          and meta["runtime"].startswith("sha256:") and valid_digest(meta["runtime"][7:]),
          "invalid worker manifest")
    check(meta["registration"] == digest(canonical(panel)), "different long inputs")
    check(set(meta["sha256"]) == {"server", *languages, *languages.values()}
          and all(map(valid_digest, meta["sha256"].values())), "invalid capture manifest")
    for path in languages.values():
        check(meta["sha256"][path] == digest((HERE / path).read_bytes()), "different source")
    if binaries is not None:
        check(all(digest((binaries / k).read_bytes()) == v for k, v in meta["sha256"].items()),
              "different capture binaries")
        encoded = {lang: base64.b64encode((binaries / lang).read_bytes()).decode() for lang in languages}
    requests, responses = {}, set()
    plan = schedule(panel, samples, toolchains=toolchains)
    for (case, arm, limit), trial in zip(plan, data["rows"], strict=True):
        name = case["case"]
        check(type(trial["limit_ms"]) is int and (trial["case"], trial["arm"], trial["limit_ms"]) == (name, arm, limit),
              "changed order or limit")
        key = name, arm
        sha = trial["request_sha256"]
        if binaries is not None and key not in requests:
            check(sha == digest(request(case, encoded[case["language"]], arm == "metered", limit)),
                  "different registered request")
        check(requests.setdefault(key, sha) == sha and valid_digest(sha)
              and valid_digest(trial["sse_sha256"]), "changed request")
        check(trial["sse_sha256"] not in responses, "reused response")
        responses.add(trial["sse_sha256"])
        result = trial["result"]
        ns = receipt(case, arm, limit, result, toolchains=toolchains)
        if arm == "native":
            samples[name].append(ns)
        yield case, arm, limit, result, ns
    check(len(set(requests.values())) == len(panel) * (2 if toolchains else 4), "reused request")


def validate(data, *, binaries=None):
    from . import default_model as model

    panel = cases()
    samples = {r["case"]: [] for r in panel}
    cases_by_id = {r["case"]: dict(r, samples=samples[r["case"]], limits={}) for r in panel}
    frozen = model.read_model()
    for case, arm, limit, result, ns in checked_trials(data, panel, samples, binaries):
        name = case["case"]
        entry = cases_by_id[name]
        if arm == "metered":
            report = model.unwrap(result)
            family = "cpp" if case["language"] == "CPP20" else "native"
            check(report["family"] == family and report["installation"]["client_sha256"] == model.NEW_CLIENT,
                  "unexpected long worker")
            entry.update(features=model.report_features(report, frozen["engine"]), metered_ns=ns)
        elif arm != "native":
            entry["limits"].setdefault(limit, []).append(result["status"] == TLE)
    return list(cases_by_id.values())


def scale_coverage(native, estimates, percent):
    """Best timing coverage if one multiplier could be chosen after the run."""
    from fractions import Fraction

    check(0 <= percent < 100, "invalid percentage")
    intervals = []
    for target, ns in zip(native, estimates, strict=True):
        check(target > 0 and ns > 0, "invalid duration")
        center = Fraction(target, ns)
        intervals.append(((100 - percent) * center, (100 + percent) * center))
    # At maximum overlap, the largest lower endpoint also covers
    # every interval in the intersection. Both boundaries count.
    return max((sum(low <= point <= high for low, high in intervals)
                for point, _ in intervals), default=0)


def score(data, prices=None):
    from . import contest, default_model as model, peer, validation

    rows = validate(data)
    if prices is None:
        prices = validation.candidates()
    native = [median(r["samples"]) for r in rows]
    # Adapt the local readings to the common arithmetic. They never join
    # the Milan training, evaluation or reference manifests.
    targets = [dict(gce_samples_ns=r["samples"]) for r in rows]
    result = dict(n=len(rows), host=data["meta"]["model"], readings=READINGS * len(rows),
                  native_median_range_ms=[min(native) / 1e6, max(native) / 1e6],
                  metered_over_native=round(sum(r["metered_ns"] for r in rows) / sum(native), 4),
                  max_spread_pct=round(max((max(r["samples"]) - min(r["samples"])) / ns * 100
                                           for r, ns in zip(rows, native, strict=True)), 2))
    for name, price in prices.items():
        estimates = [model.estimate_ns(r["features"], price) for r in rows]
        unanimous, all_trials, limits = [], [], []
        for row, ns in zip(rows, estimates, strict=True):
            for limit, votes in row["limits"].items():
                timeout = ns > limit * 1_000_000
                all_trials.extend((actual, timeout) for actual in votes)
                if len(set(votes)) == 1:
                    unanimous.append((votes[0], timeout))
                    limits.append((ns, limit, votes[0]))
        # Check changes of loop order holding the task, input matrices,
        # language, compiler and output oracle constant.
        matrix = {}
        for r, ns, ref in zip(rows, estimates, native, strict=True):
            if r["problem"] in ("row", "column"):
                key = r["language"], int(r["stdin"].split()[1])
                matrix.setdefault(key, {})[r["problem"]] = (ns, ref)
        correct = dict.fromkeys(LANGUAGES, 0)
        for (language, _), pair in matrix.items():
            a, x = pair["row"]
            b, y = pair["column"]
            correct[language] += (a - b) * (x - y) > 0
        # Optimize each diagnostic separately. No multiplier enters the estimate.
        bounds = dict(max_within_20pct=scale_coverage(native, estimates, 20),
                      max_within_30pct=scale_coverage(native, estimates, 30),
                      unanimous=contest.scale_bounds(limits))
        result[name] = dict(timing=peer.compare(targets, estimates), scale_bounds=bounds,
                            unanimous=model.verdict_errors(unanimous),
                            split=2 * len(rows) - len(unanimous), trials=model.verdict_errors(all_trials),
                            matrix_order=dict(n=len(matrix), correct=sum(correct.values()), by_language=correct))
    return result


def compare(first, second):
    """Pair identical full-budget requests. Each schedule chooses its own tight limits."""
    from . import default_model as model

    check(first["meta"] == second["meta"], "different experiment manifests")
    before, after = validate(first), validate(second)
    same_reports = dict.fromkeys(LANGUAGES, 0)
    languages = {r["case"]: r["language"] for r in before}
    for left, right in zip(first["rows"], second["rows"], strict=True):
        if left["arm"] in ("native", "metered"):
            check(left["request_sha256"] == right["request_sha256"], "different full-budget request")
            if left["arm"] == "metered":
                if model.unwrap(left["result"]) == model.unwrap(right["result"]):
                    same_reports[languages[left["case"]]] += 1
    frozen = model.read_model()
    changes = []
    medians = []
    overlap = 0
    for left, right in zip(before, after, strict=True):
        check(left["case"] == right["case"], "different input")
        ns, other = (model.estimate_ns(r["features"], frozen) for r in (left, right))
        changes.append(100 * abs(other - ns) / ns)
        medians.append(tuple(median(r["samples"]) for r in (left, right)))
        overlap += len(left["limits"].keys() & right["limits"].keys())
    total, other = map(sum, zip(*medians, strict=True))
    return dict(n=len(before), same_metered_reports=sum(same_reports.values()), by_language=same_reports,
                same_estimates=changes.count(0),
                max_estimate_change_pct=round(max(changes), 4),
                same_limits=overlap, native_ratio=round(other / total, 4),
                native_median_change_pct=round(median(100 * abs(b - a) / a for a, b in medians), 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_mutually_exclusive_group()
    operations.add_argument("--capture", action="store_true")
    operations.add_argument("--capture-toolchains", action="store_true")
    operations.add_argument("--capture-registered", action="store_true")
    operations.add_argument("--capture-alternating", action="store_true")
    operations.add_argument("--capture-nonzero", action="store_true")
    operations.add_argument("--capture-close", action="store_true")
    operations.add_argument("--capture-crossover", action="store_true")
    operations.add_argument("--capture-solver-pairs", action="store_true")
    operations.add_argument("--capture-languages", choices=("forward", "reverse"))
    operations.add_argument("--capture-native-clocks", action="store_true")
    operations.add_argument("--capture-fixed", action="store_const", const=FIXED_LIMITS)
    operations.add_argument("--capture-windows", action="store_true")
    operations.add_argument("--capture-sustained", action="store_const", const=SUSTAINED_LIMITS, dest="capture_fixed")
    operations.add_argument("--pack", type=Path, help="validate a complete worker stream and save it")
    parser.add_argument("--binaries", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if (args.capture or args.capture_languages or args.capture_toolchains or args.capture_registered or
            args.capture_nonzero or args.capture_crossover or args.capture_native_clocks or
            args.capture_solver_pairs or args.capture_close or args.capture_fixed or args.capture_alternating or
            args.capture_windows):
        capture(toolchains=args.capture_toolchains, registered=args.capture_registered,
                crossover=args.capture_crossover, native_clocks=args.capture_native_clocks,
                solver_pairs=args.capture_solver_pairs, nonzero=args.capture_nonzero, close=args.capture_close,
                languages=args.capture_languages, fixed=args.capture_fixed, alternating=args.capture_alternating,
                windows=args.capture_windows)
        return
    from . import revision

    if args.pack:
        if not args.binaries or args.archive.exists():
            parser.error("supply --binaries and choose an unused archive path")
        meta, *rows = map(revision.model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
        validate(data, binaries=args.binaries)
        revision.write(args.archive, data)
    else:
        data = revision.read(args.archive)
    print(json.dumps(score(data), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
