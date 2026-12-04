"""Build eight bounded terminal-verdict fixtures and freeze their HTTP requests."""

import argparse
import base64
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
RE, MLE = "Runtime Error", "Memory Limit Exceeded"
FIXTURES = (
    ("verdict-cpp-exit", "exit.cpp", RE),
    ("verdict-cpp-abort", "abort.cpp", RE),
    ("verdict-rust-panic", "panic.rs", RE),
    ("verdict-rust-exit", "exit.rs", RE),
    ("verdict-cpp-heap", "heap.cpp", MLE),
    ("verdict-cpp-anonymous", "anonymous.cpp", MLE),
    ("verdict-rust-vector", "vector.rs", MLE),
    ("verdict-rust-chunks", "chunks.rs", MLE),
)


def digest(raw):
    return sha256(raw).hexdigest()


def prepare(destination):
    cases = []
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / "requests"
        staging.mkdir()
        binary = Path(temp) / "Main"
        for case_id, filename, expected in FIXTURES:
            source = HERE / filename
            cpp = source.suffix == ".cpp"
            language = "CPP20" if cpp else "RUST2024"
            compiler = ("g++", "-std=c++20", "-O2", "-static") if cpp else (
                "rustc", "--edition", "2024", "-O", "-C", "target-feature=+crt-static",
            )
            subprocess.run([*compiler, source, "-o", binary], timeout=240, check=True)
            data = binary.read_bytes()
            limits = dict(time_ms=5000, wall_time_ms=15000, memory_mb=64 if expected == MLE else 128,
                          output_bytes=16384)
            request = dict(lang=language, problem_id=case_id, entry_point="Main", stdin="",
                           binaries=[dict(name="Main", data_b64=base64.b64encode(data).decode())],
                           emit_logs=True, capture_limits=dict(stdout_bytes=16384),
                           expected_stdout="", limits=limits)
            wire = json.dumps(request, separators=(",", ":"), allow_nan=False).encode()
            (staging / (case_id + ".json.gz")).write_bytes(gzip.compress(wire, mtime=0))
            cases.append(dict(case_id=case_id, language=language, expected_status=expected,
                              source=filename, source_sha256=digest(source.read_bytes()),
                              artifact_sha256=digest(data), memory_mb=limits["memory_mb"],
                              request_sha256=digest(wire)))
        (staging / "manifest.json").write_text(json.dumps(dict(cases=cases), indent=2, sort_keys=True) + "\n")
        destination.mkdir(exist_ok=False)
        staging.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.destination.resolve())
