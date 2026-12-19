"""Native 96 ms decisions for two exit-code-1 successor submissions.

The separate 1000 ms controls and both controller arms supply no labels.
Keep all six votes for each input, including the split decision on holdout.
"""
import base64
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import deadline_holdout as deadline, default_model as model, margin_holdout as margin
from . import observations, revision, worker_holdout as worker
from .archive_panel import digest, verified
from collect import require, uint


ARCHIVE = model.HERE / "nonzero-reference.json.gz"
REFERENCE = "ec6be951f88035f7655e3d5a7e88cff25a0627c07187abd58deba5bb1f62debd"
REQUESTS = "a9c5f5afc66d023cbd888ae90ceab4c9c10b03bfb6acacff9c3c1c79cce05ffc"
PANEL = "gce-v13-runtime-error-boundary/"
REGISTRATION = "9631459d67aeb4b5cfd4a9167e4b335b718ec8e7dc30a3b30398005bcb77def4"
INFRASTRUCTURE = "55380ea11819c5b10f75484e65da244aee9e10527bed012e34ff2faa396f3af9"
SOURCES = {
    "pointer": "5a139acc273f486afcab9dffb77e106216aa661bf1eae45dd8b1347ea0258218",
    "block_jumps": "0779a4ae62c6888c8b8fd1478b1811916eb14dbdedf405927518d52aeb0b129c",
}
PATTERNS = ("linear", "permuted", "holdout")
LIMIT = 96
RE, TLE = "Runtime Error", "Time Limit Exceeded"


def checked(rows):
    require(type(rows) is list and model.fingerprint(rows) == REFERENCE
            and all(type(row["trials"]) is list for row in rows), "changed nonzero references")
    return rows


def references():
    return checked(revision.read(ARCHIVE))


def receipt(response, stdout, oracle):
    source, ns, peak = observations.cpu_sample(response)
    require(source == "wait_rusage" and not response.get("stdout_truncated") and not response.get("stderr_truncated")
            and not any(k.startswith("work_measurement") for k in response), "not an ordinary native exit")
    status, reason = response["status"], response["verdict_source"]
    if status == RE:
        require(reason == "exit_code" and uint(response.get("exit_code"), "exit") == 1
                and ns <= LIMIT * 1_000_000 and response["stdout"] == stdout == oracle, "wrong nonzero exit")
    else:
        require(status == TLE and reason == "cpu_time" and "exit_code" not in response
                and peak > LIMIT * 1_000_000 and oracle.startswith(stdout), "wrong native timeout")
    return dict(status=status, verdict_source=reason, exit_code=response.get("exit_code"), cpu_ns=ns,
                process_clock_peak_ns=peak, stdout_sha256=digest(stdout.encode()))


def attach(sources, reg, rows, cases):
    hosts = model.decode_report(verified(deadline.read(sources, PANEL + "evidence/infrastructure.json"), INFRASTRUCTURE))
    for key in ("instance_id", "boot_disk_id", "boot_sha256"):
        require(len({hosts[b][key] for b in deadline.BOOTS}) == 2, "reused native host")
    for boot in deadline.BOOTS:
        host = hosts[boot]
        machine = host["platform"]
        raw = verified(deadline.read(sources, f"{PANEL}evidence/{boot}.tar.gz"), host["raw_sha256"])
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            place = model.decode_report(archive.extractfile("output/platform.json").read())
            records = archive.extractfile("output/trials.jsonl").read().splitlines()
            traces = list(map(model.decode_report, archive.extractfile("output/exec-trace.txt")))
        before, after = place["before"].split(), place["after"].split()
        require(host["exit"] == 0 and host["archive_sha256"] == reg["archive_sha256"]
                and machine["cpu_platform"] == "AMD Milan" and machine["machine_type"] == "n2d-standard-4"
                and machine["threads_per_core"] == 1 and place["phase"] == boot
                and place["boot_sha256"] == host["boot_sha256"] and place["affinity"] == [1]
                and place["cpuset"] == place["siblings"] == "1"
                and before[0] == after[0] == "cpu1" and before[8] == after[8]
                and place["plan_sha256"] == reg["payload"]["plan.json"] and len(records) == reg["expected_rows"]["."],
                "different nonzero host or plan")
        for i, (raw, (ordinal, events)) in enumerate(zip(records, traces, strict=True)):
            trial = model.decode_report(raw)
            require(uint(ordinal, "ordinal") == i == uint(trial["index"], "index"), "different native order")
            pattern, solver, ms, mode = trial["cell"]
            if trial["arm"] != "native" or ms != LIMIT or (pattern, solver) not in rows:
                continue
            row = rows[pattern, solver]
            require(trial["endpoint"] == "native" and mode == "correct"
                    and trial["request_sha256"] == row["request_sha256"], "different nonzero request")
            margin.native_exec(events)
            outcome = receipt(trial["result"], trial["stdout"], cases[pattern]["expected_stdout"])
            row["trials"].append(dict(outcome, boot=boot, index=i, rep=uint(trial["rep"], "rep"),
                                      native_sha256=model.fingerprint(trial)))
    for row in rows.values():
        require([(t["boot"], t["rep"]) for t in row["trials"]]
                == [(b, r) for b in deadline.BOOTS for r in range(3)], "missing native repetition")
        votes = {t["status"] for t in row["trials"]}
        row["unanimous"] = votes.pop() if len(votes) == 1 else None


def binaries(sources, reg, libdir):
    opts = [] if libdir is None else ["-B" + str(libdir) + "/", "-L" + str(libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = worker.POINTER + "/solvers/common.hpp"
        (root / "common.hpp").write_bytes(verified(deadline.read(sources, path), worker.HEADERS[path]))
        result = {}
        for name, sha in SOURCES.items():
            original = verified(deadline.read(sources, f"{worker.POINTER}/solvers/{name}.cpp"), sha)
            # Exactly the source edit in the original panel's prepare.py.
            src = original[:-2] + b"    return 1;\n}\n"
            source, target = root / (name + ".cpp"), root / name
            source.write_bytes(src)
            subprocess.run(["g++", *opts, "-std=c++20", "-O2", "-pipe", "-static", "-s",
                            "-Wl,--build-id=none", source, "-o", target], check=True)
            solver = name + "_nonzero"
            result[solver] = digest(src), verified(target.read_bytes(), reg["payload"]["bin/" + solver])
        return result


def _capture(sources, libdir):
    reg = model.decode_report(verified(deadline.read(sources, PANEL + "registration.json"), REGISTRATION))
    builds = binaries(sources, reg, libdir)
    cases, rows = {}, {}
    docs = worker.metadata(sources, worker.SUCCESSOR)
    for pattern, _, problem, item, _ in worker.graphs(sources, worker.SUCCESSOR, docs):
        cases[pattern] = item
        for solver, (src, elf) in builds.items():
            # The historical native request predates the separate diagnostic
            # envelope in worker_inputs. Its JSON field order is significant.
            artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(elf).decode())
            body = dict(problem_id=problem, lang="CPP20", binaries=[artifact], stdin=item["stdin"],
                        expected_stdout=item["expected_stdout"], emit_logs=True,
                        limits=dict(time_ms=LIMIT, wall_time_ms=60000, memory_mb=768, output_bytes=8 << 20))
            identity = json.dumps([pattern, solver, LIMIT, "correct"], separators=(",", ":"))
            sha = reg["request_sha256"][identity]
            verified(json.dumps(body).encode(), sha)
            rows[pattern, solver] = dict(case=f"nonzero/{pattern}/{solver}", pattern=pattern, solver=solver,
                                         problem=problem, language="CPP20", limit_ms=LIMIT, source_sha256=src,
                                         binary_sha256=digest(elf), input_sha256=digest(item["stdin"].encode()),
                                         expected_sha256=digest(item["expected_stdout"].encode()),
                                         request_sha256=sha, trials=[])
    require(tuple(cases) == PATTERNS, "different successor inputs")
    attach(sources, reg, rows, cases)
    return [(row, builds[solver][1], cases[key]["stdin"].encode(), cases[key]["expected_stdout"].encode())
            for (key, solver), row in rows.items()]


def registration(sources: Path, libdir: Path | None = None):
    packets = _capture(sources, libdir)
    checked([packet[0] for packet in packets])
    yield from packets
