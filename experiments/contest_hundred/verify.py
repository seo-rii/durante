"""Compile each exported submission once and check all 100 registered answers locally."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def checked(folder, row, field):
    path = folder / row[field]
    if hashlib.sha256(path.read_bytes()).hexdigest() != row[field + "_sha256"]:
        raise ValueError(f'{row["case_id"]}: {field} differs from the registered bytes')
    return path


def build(language, source, work):
    if language == "CPP20":
        subprocess.run(["g++", "-std=c++20", "-O2", source, "-o", work / "Main"], check=True)
        return [work / "Main"]
    if language == "RUST2024":
        subprocess.run(["rustc", "-O", "--edition", "2024", source, "-o", work / "Main"], check=True)
        return [work / "Main"]
    if language == "JAVA21":
        subprocess.run(["javac", "-d", work, source], check=True)
        return ["java", "-cp", work, "Main"]
    if language == "ERLANG":
        subprocess.run(["erlc", "-o", work, source], check=True)
        return ["erl", "+S", "1:1", "+A", "1", "-noshell", "-pa", work, "-s", "sol", "main", "-s", "erlang", "halt"]
    if language == "PYPY3":
        return ["pypy3", source]
    if language == "JAVASCRIPT":
        return ["node", source]
    raise ValueError(f"unknown language {language}")


def verify(folder, registration=Path(__file__).with_name("manifest.json")):
    manifest = registration.read_bytes()
    if (folder / "manifest.json").read_bytes() != manifest:
        raise ValueError("export is not the registered suite")
    groups = defaultdict(list)
    for row in json.loads(manifest)["cases"]:
        groups[row["problem"]].append(row)
    if len(groups) != 20 or any(len(rows) != 5 for rows in groups.values()):
        raise ValueError("expected five cases for each of twenty problems")
    with tempfile.TemporaryDirectory() as tmp:
        for problem, rows in groups.items():
            work = Path(tmp) / problem
            work.mkdir()
            source = checked(folder, rows[0], "source")
            cmd = build(rows[0]["language"], source, work)
            for row in rows:
                if checked(folder, row, "source") != source or row["language"] != rows[0]["language"]:
                    raise ValueError(f"{problem}: expected a single registered submission")
                with checked(folder, row, "stdin").open("rb") as given:
                    actual = subprocess.run(cmd, cwd=work, stdin=given, capture_output=True, timeout=120)
                if actual.returncode or actual.stdout != checked(folder, row, "stdout").read_bytes():
                    raise ValueError(f'{row["case_id"]}: wrong output or exit {actual.returncode}; '
                                     f'stderr={actual.stderr[-240:]!r}')
            print(f"{problem}: 5/5", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("manifest.json"),
                        help="expected independent registration for the exported suite")
    args = parser.parse_args()
    verify(args.export.resolve(), args.manifest)
