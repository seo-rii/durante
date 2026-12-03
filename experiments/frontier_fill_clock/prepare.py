"""Register twelve fresh frontier inputs with the original CPU-1 timing instruments."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_fill_clock.corpus import export
from experiments.frontier_short_clock import prepare as previous


def schedule(cases):
    names = sorted(row["case"] for row in cases)
    assert len(names) == len(set(names)) == 12 and all(r["split"] == "holdout" for r in cases)
    counts = Counter()
    order = []
    for turn in range(11):
        # Shift the first input by five places; alternate traversal direction.
        for step in range(12):
            index = (5 * turn + (11 - step if turn % 2 else step)) % 12
            name = names[index]
            mode = "histogram" if (index + turn) % 11 in (2, 7) else "native"
            order.append((name, "frontier", counts[name, mode], mode, "profile" if mode == "histogram" else "native"))
            counts[name, mode] += 1
    assert all((counts[name, "native"], counts[name, "histogram"]) == (9, 2) for name in names)
    return order


def manifest(corpus):
    return previous.manifest(corpus, guest_path=HERE / "guest.py", clock_schedule=schedule, include_order=True)


def prepare(registered_files, corpus, output):
    return previous.prepare(registered_files, corpus, output, build_manifest=manifest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("registered_files", "archive", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        export(folder)
        args.registration.write_bytes(previous.encoded(prepare(args.registered_files, folder, args.archive)))
