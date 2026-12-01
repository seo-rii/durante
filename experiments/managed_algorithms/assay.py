"""Run the eight sealed short Aonohako algorithm cases on one local Linux CPU."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from collect import collect

PANEL_SHA = "d1585ef6c03497984a24456593a9b6dc7315a741ed69defe30b3044a4dde2012"
DR_FLAGS = ["-quiet", "-follow_children", "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M"]
ORDER = ("native", "counted", "counted", "native", "native", "counted")
TIMEOUT = 90
KINDS = ("jvm", "beam", "pypy", "js")
QUALITY_FIELDS = ("quality", "signals_observed", "rep_telemetry_status", "unsupported_rep_entries")
CASES = tuple(f"{k}-{p}-short" for p in ("subset-sum", "euler-trail") for k in KINDS)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def open_panel(archive, dest):
    if digest(archive) != PANEL_SHA:
        raise ValueError("panel archive does not match enrollment")
    with tarfile.open(archive) as stream:
        for member in stream:
            path = Path(member.name)
            if not member.isfile() or path.is_absolute() or ".." in path.parts:
                raise ValueError(f"unexpected panel member {member.name}")
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(stream.extractfile(member).read())
    panel = json.loads((dest / "panel.json").read_bytes())
    for name, expected in panel["files"].items():
        if digest(dest / name) != expected:
            raise ValueError(f"changed panel file {name}")
    return {r["case"]: r for r in panel["cases"] if r["case"] in CASES}


def beam_runtime(otp_root, root, flavor=None):
    erts, = sorted(otp_root.glob("erts-*/bin"))
    erl = erts / "erlexec"
    env = dict(ROOTDIR=str(otp_root), BINDIR=str(erts), EMU="beam", PROGNAME="erl")
    flags = ["+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]
    if flavor:
        flags = ["-emu_flavor", flavor, *flags]
    argv = [erl, *flags, "-pa", root / "bin", "-s", "managed_panel", "main", "-s", "erlang", "halt"]
    version = [erl, *flags, "-eval", 'io:format("~s~n",[erlang:system_info(system_version)]),halt().']
    return argv, env, version, erts / ("beam.emu" if flavor == "emu" else "beam.smp")


def runtimes(args, root):
    pypy_env = {"LD_LIBRARY_PATH": args.pypy_library_path} if args.pypy_library_path else {}
    return {
        "jvm": ([args.java, "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx512m",
                 "-cp", root / "bin", "Main"], {}, [args.java, "-version"], args.java),
        "beam": beam_runtime(args.erlang_root, root, args.beam_flavor),
        "pypy": ([args.pypy, root / "src/solve.py"], pypy_env, [args.pypy, "--version"], args.pypy),
        "js": ([args.node, root / "src/solve.js"], {}, [args.node, "--version"], args.node),
    }


def child_cpu_us():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime + r.ru_stime) * 1_000_000)


def trial(cmd, env, data, cwd, records):
    before = child_cpu_us()
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, start_new_session=True)
    expired = False
    try:
        stdout, stderr = p.communicate(data, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        expired = True
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = p.communicate()
    row = dict(exit_code=p.returncode, timed_out=expired, cpu_us=child_cpu_us() - before,
               stdout_sha256=hashlib.sha256(stdout).hexdigest(), stderr_bytes=len(stderr))
    if records is not None:
        result = collect(records, p.pid)
        row["counter"] = {k: result[k] for k in (
            "complete", "valid", "instructions", "rep_bytes_enabled", "process_count", "image_count", "reason", *QUALITY_FIELDS
        ) if k in result}
    return row


def measure_case(name, root, argv, env, data, drrun, client):
    for offset, mode in enumerate(ORDER):
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            work = Path(tmp)
            records = None
            cmd = argv
            if mode == "counted":
                records = work / "records"
                records.mkdir(mode=0o700)
                cmd = [drrun, *DR_FLAGS, "-c", client, "-outdir", records, "-rep_bytes", "--", *argv]
            row = trial(cmd, env, data, work, records)
            yield dict(case=name, mode=mode, index=offset, **row)


def measure(args, root, cases):
    cpu = args.cpu if args.cpu is not None else min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "ERL_CRASH_DUMP": "/dev/null"}
    tools = runtimes(args, root)
    release = args.sdk / "lib64/release/libdynamorio.so"
    drrun = args.sdk / "bin64/drrun"
    sdk = json.loads((args.sdk / ".durante-runtime.json").read_bytes())
    ids = {}
    for name, (_, extra, version, exe) in tools.items():
        version_text = subprocess.check_output(version, env=env | extra, stderr=subprocess.STDOUT,
                                               text=True, timeout=TIMEOUT).strip()
        ids[name] = dict(version=version_text, executable_sha256=digest(exe))
    argv, extra, version, _ = tools["beam"]
    probe = [*version[:-1], 'io:format("~p~n",[erlang:system_info(emu_flavor)]),halt().']
    flavor = subprocess.check_output(probe, env=env | extra, text=True, timeout=TIMEOUT).strip()
    if args.beam_flavor and flavor != args.beam_flavor:
        raise ValueError(f"requested {args.beam_flavor}, observed {flavor}")
    ids["beam"].update(flavor=flavor, launcher_sha256=digest(argv[0]))
    cpu_model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                     if line.startswith("model name"))
    evidence = dict(counter_quality_version=1, panel_sha256=PANEL_SHA, cpu=cpu, cpu_model=cpu_model, runtime_ids=ids,
                    sdk_inputs=sdk["inputs"], drrun_sha256=digest(drrun), core_sha256=digest(release),
                    client_sha256=digest(args.client), samples=[])
    for name in CASES:
        case = cases[name]
        argv, extra, _, _ = tools[case["language"]]
        data = (root / case["input"]).read_bytes()
        evidence["samples"].extend(measure_case(name, root, argv, env | extra, data, drrun, args.client))
    return evidence


def counter_quality(counter, required):
    if not required and not any(key in counter for key in QUALITY_FIELDS):
        return "not_recorded"
    if not all(key in counter for key in QUALITY_FIELDS):
        raise ValueError("incomplete signal/REP quality fields")
    signals, unsupported = counter["signals_observed"], counter["unsupported_rep_entries"]
    if any(type(n) is not int or n < 0 for n in (signals, unsupported)):
        raise ValueError("invalid event counts")
    signal_quality = "signals_observed" if signals else "uninterrupted"
    rep_status = "partial" if unsupported else "movs_stos_only"
    if counter["quality"] != signal_quality or counter["rep_telemetry_status"] != rep_status:
        raise ValueError("inconsistent signal/REP telemetry")
    return f"{signal_quality}/{rep_status}"


def summarize(evidence, cases, names=CASES):
    if evidence["panel_sha256"] != PANEL_SHA or set(cases) != set(names):
        raise ValueError("different panel enrollment")
    version = evidence.get("counter_quality_version")
    if version is not None and (type(version) is not int or version != 1):
        raise ValueError("unsupported counter quality version")
    result = {}
    slots = [(name, mode, i) for name in names for i, mode in enumerate(ORDER)]
    for row, (name, mode, offset) in zip(evidence["samples"], slots, strict=True):
        if (row["case"], row["mode"], row["index"]) != (name, mode, offset):
            raise ValueError("missing, reordered or duplicated trial")
        if type(row["cpu_us"]) != int or row["cpu_us"] <= 0:
            raise ValueError("missing or nonpositive child CPU time")
        cell = result.setdefault(name, {"native": [], "counted": [], "failures": [], "counter_quality": {}})
        counter = row.get("counter")
        if (mode == "counted") != (counter is not None):
            raise ValueError("trial is missing its counter status or has an unexpected counter")
        if row["timed_out"] or row["exit_code"] != 0:
            cell["failures"].append(f"{offset}: timeout={row['timed_out']} exit={row['exit_code']}")
        elif row["stdout_sha256"] != cases[name]["stdout_sha256"]:
            cell["failures"].append(f"{offset}: wrong output")
        elif counter is not None and not (
            counter["valid"] is True and counter["complete"] is True and counter.get("rep_bytes_enabled") is True
            and type(counter.get("instructions")) is int and counter["instructions"] > 0
        ):
            cell["failures"].append(f"{offset}: {counter.get('reason', 'invalid counter')}")
        else:
            cell[mode].append(row["cpu_us"])
            if counter is not None:
                key = counter_quality(counter, required=version == 1)
                cell["counter_quality"][key] = cell["counter_quality"].get(key, 0) + 1
    for cell in result.values():
        if not cell["failures"]:
            cell["overhead"] = median(cell["counted"]) / median(cell["native"])
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--panel", required=True, type=Path)
    cli.add_argument("--evidence", required=True, type=Path)
    cli.add_argument("--measure", action="store_true")
    for name in ("sdk", "client", "java", "erlang-root", "node", "pypy"):
        cli.add_argument("--" + name, type=lambda p: Path(p).resolve())
    cli.add_argument("--beam-flavor", choices=["emu"], help="use the packaged Erlang interpreter for the whole panel")
    cli.add_argument("--pypy-library-path")
    cli.add_argument("--cpu", type=int)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = open_panel(args.panel, root)
        if args.measure:
            if not all((args.sdk, args.client, args.java, args.erlang_root, args.node, args.pypy)):
                cli.error("measurement requires the SDK, client, java, erlang-root, node and pypy")
            with args.evidence.open("x") as f:
                evidence = measure(args, root, cases)
                json.dump(evidence, f, indent=2)
                f.write("\n")
        else:
            evidence = json.loads(args.evidence.read_bytes())
        result = summarize(evidence, cases)
        print(json.dumps(result, indent=2))
        return int(any(cell["failures"] for cell in result.values()))


if __name__ == "__main__":
    raise SystemExit(main())
