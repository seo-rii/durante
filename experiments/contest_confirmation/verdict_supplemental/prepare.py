"""Build a separate, bounded six-runtime verdict packet from frozen sources."""

import argparse
import base64
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
STATUSES = {"error": "Runtime Error", "memory": "Memory Limit Exceeded"}
RUNTIMES = (
    ("cpp", "CPP20", "main.cpp", "Main", 64),
    ("rust", "RUST2024", "main.rs", "Main", 64),
    ("java", "JAVA21", "Main.java", "Main", 128),
    ("erlang", "ERLANG", "sol.erl", "sol:main", 128),
    ("pypy", "PYPY3", "main.py", "Main.py", 128),
    ("node", "JAVASCRIPT", "main.js", "Main.js", 128),
)


def digest(data):
    return sha256(data).hexdigest()


def pretty(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def registration():
    return dict(cases=[
        dict(case_id=f"verdict2-{label}-{mode}", language=language, entry_point=entry,
             source=filename, source_sha256=digest((HERE / filename).read_bytes()), stdin=mode + "\n",
             expected_status=status, memory_mb=128 if mode == "error" else memory_limit)
        for label, language, filename, entry, memory_limit in RUNTIMES
        for mode, status in STATUSES.items()
    ])


def artifacts(language, source, directory):
    if language == "PYPY3":
        return {"Main.py": source.read_bytes()}
    if language == "JAVASCRIPT":
        return {"Main.js": source.read_bytes()}
    if language == "CPP20":
        command = ["g++", "-std=c++20", "-O2", "-static", source, "-o", "Main"]
        names = ("Main",)
    elif language == "RUST2024":
        command = ["rustc", "--edition", "2024", "-O", "-C", "target-feature=+crt-static", source, "-o", "Main"]
        names = ("Main",)
    elif language == "JAVA21":
        command = ["javac", "--release", "21", "-encoding", "UTF-8", "-d", ".", source]
        names = ("Main.class",)
    elif language == "ERLANG":
        staged = directory / "sol.erl"
        staged.write_bytes(source.read_bytes())
        command = [
            "erl", "+S", "1", "+A", "1", "-noshell", "-eval",
            'case compile:file("sol.erl",[deterministic,{outdir,"."},report_errors,report_warnings]) of '
            '{ok,sol} -> halt(0); _ -> halt(1) end.',
        ]
        names = ("sol.beam",)
    else:
        raise ValueError(f"unknown fixture runtime {language}")
    subprocess.run(command, cwd=directory, check=True, timeout=120)
    return {name: (directory / name).read_bytes() for name in names}


def prepare(destination):
    source_manifest = pretty(registration())
    if source_manifest != (HERE / "registration.json").read_bytes():
        raise ValueError("fixture sources differ from the frozen supplemental registration")
    cases = []
    with TemporaryDirectory(prefix=".verdict-supplemental-", dir=destination.parent) as temp:
        files = {}
        staging = Path(temp) / "packet"
        staging.mkdir()
        for case in registration()["cases"]:
            if case["language"] not in files:
                directory = Path(temp) / case["language"]
                directory.mkdir()
                files[case["language"]] = artifacts(case["language"], HERE / case["source"], directory)
            binaries = files[case["language"]]
            limits = dict(time_ms=5000, wall_time_ms=15000, memory_mb=case["memory_mb"], output_bytes=16384)
            request = dict(lang=case["language"], problem_id=case["case_id"], entry_point=case["entry_point"],
                           stdin=case["stdin"], binaries=[dict(name=k, data_b64=base64.b64encode(v).decode())
                                                         for k, v in sorted(binaries.items())],
                           emit_logs=True, capture_limits=dict(stdout_bytes=16384), expected_stdout="", limits=limits)
            wire = json.dumps(request, separators=(",", ":"), allow_nan=False).encode()
            (staging / (case["case_id"] + ".json.gz")).write_bytes(gzip.compress(wire, mtime=0))
            cases.append(dict(case, artifact_digests={k: digest(v) for k, v in binaries.items()},
                              request_sha256=digest(wire)))
        (staging / "manifest.json").write_bytes(pretty(dict(cases=cases, source_registration_sha256=digest(source_manifest))))
        destination.mkdir(exist_ok=False)
        staging.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, nargs="?")
    args = parser.parse_args()
    if args.destination is None:
        import sys
        sys.stdout.buffer.write(pretty(registration()))
    else:
        prepare(args.destination.resolve())
