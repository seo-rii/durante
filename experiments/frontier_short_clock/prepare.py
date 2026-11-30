"""Build the short-input package with the executable, runtime and profiler from the loop study."""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.operand_checkpoint_cost.prepare import digest, write_payload
from experiments.frontier_short_clock.guest import schedule

PRIOR = HERE.parent / "contest_loop_clock"
SOURCE_HASH = "1321ef94261089a84d48466fae4024ce5e23829ef68d30fa22288bbfea47873b"


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def manifest(corpus, *, guest_path=HERE / "guest.py", clock_schedule=schedule, include_order=False,
             registered_solvers=("frontier",)):
    source = (PRIOR / "registration.json").read_bytes()
    assert digest(source) == SOURCE_HASH
    prior = json.loads(source)
    old = {r["file"]: r["sha256"] for r in prior["files"]}
    scripts = {
        "guest.py": guest_path, "loop_guest.py": PRIOR / "guest.py",
        "prior_guest.py": HERE.parent / "connectivity_latency/guest.py",
        "reader.py": ROOT / "collect.py", "model.py": HERE.parent / "connectivity_latency/model.py",
        "study.py": HERE.parent / "connectivity_latency/study.py",
    }
    values = {name: path.read_bytes() for name, path in scripts.items()}
    for name in ("study.py", "model.py", "reader.py", "prior_guest.py"):
        assert digest(values[name]) == old[name]
    assert digest(values["loop_guest.py"]) == old["guest.py"]
    programs = {"bin/" + solver for solver in registered_solvers}
    assert programs and programs <= old.keys()
    external = {n: h for n,h in old.items() if n.startswith("runtime/dynamorio/")
                or n in programs or n == "profile/libloop_profile.so"}
    assert len(external) == 5 + len(programs)
    data = (corpus / "corpus.json").read_bytes()
    cases = json.loads(data)["cases"]
    expected = {}
    cells = set()
    for row in cases:
        n = row["case"]
        solver = row["solver"]
        assert re.fullmatch(r"[a-z0-9-]+", n) and solver in registered_solvers
        assert (n, solver) not in cells and str(row["problem"]) == "3610093"
        cells.add((n, solver))
        assert n not in expected or expected[n] == row["stdout_sha256"]
        expected[n] = row["stdout_sha256"]
        path = "inputs/" + n
        values[path] = (corpus/path).read_bytes()
        assert digest(values[path]) == row["input_sha256"]
    plan = dict(cases=cases, expected=expected)
    order = clock_schedule(cases)
    if include_order:
        plan["order"] = [list(cell) for cell in order]
    values["panel.json"] = encoded(plan)
    hashes = {**external, **{k:digest(v) for k,v in values.items()}}
    reg = dict(**plan, parent_registration_sha256=SOURCE_HASH, reference_commit=prior["reference_commit"],
               corpus_sha256=digest(data), schedule_sha256=digest(encoded(order)),
               files=[dict(file=k, sha256=v) for k,v in sorted(hashes.items())])
    return reg, external, values


def prepare(registered_files, corpus, output, *, build_manifest=manifest):
    reg, external, contents = build_manifest(corpus)
    for name, expected in external.items():
        blob = (registered_files / name).read_bytes()
        assert digest(blob) == expected, name
        contents[name] = blob
    write_payload(contents, output)
    return dict(reg, archive_sha256=digest(output.read_bytes()))


if __name__ == "__main__":
    from experiments.frontier_short_clock.corpus import export
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("registered_files", "archive", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        export(folder)
        args.registration.write_bytes(encoded(prepare(args.registered_files, folder, args.archive)))
