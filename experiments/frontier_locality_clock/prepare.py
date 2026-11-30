"""Register every input, pinned executable and observer, guest scripts and rotated schedule."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_locality_clock.corpus import export
from experiments.frontier_short_clock import prepare as previous

LOCALITY_CLIENT = "profile/libfrontier_locality.so"
LOCALITY_CLIENT_SHA256 = "20fd09120e824684fa1d9486b92597538f03c9238f95938061c0ddb99aa811ec"


def schedule(cases):
    names = sorted(row["case"] for row in cases)
    assert len(names) == len(set(names)) == 18 and all(r["split"] == "holdout" for r in cases)
    count = Counter()
    order = []
    for turn in range(13):
        # Rotate by five across the eighteen inputs and reverse alternate passes.
        for step in range(len(names)):
            index = (5 * turn + (len(names) - 1 - step if turn % 2 else step)) % len(names)
            name = names[index]
            phase = (index + turn) % 13
            mode = {2: "histogram", 8: "histogram", 5: "locality", 11: "locality"}.get(phase, "native")
            order.append((name, "frontier", count[name, mode], mode, "profile" if mode == "histogram" else mode))
            count[name, mode] += 1
    assert all([count[name, m] for m in ("native", "histogram", "locality")] == [9, 2, 2] for name in names)
    return order


def manifest(corpus):
    reg, external, contents = previous.manifest(corpus, guest_path=HERE / "guest.py", clock_schedule=schedule,
                                               include_order=True)
    external[LOCALITY_CLIENT] = LOCALITY_CLIENT_SHA256
    contents["observation.py"] = (HERE / "observation.py").read_bytes()
    hashes = {**external, **{name: previous.digest(data) for name, data in contents.items()}}
    reg["files"] = [dict(file=name, sha256=h) for name, h in sorted(hashes.items())]
    return reg, external, contents


def prepare(registered_files, corpus, output):
    return previous.prepare(registered_files, corpus, output, build_manifest=manifest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("registered_files", "archive", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        directory = Path(scratch)
        export(directory)
        args.registration.write_bytes(previous.encoded(prepare(args.registered_files, directory, args.archive)))
