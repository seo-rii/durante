"""Enroll all three unmodified coin solvers, the original profiler, and the full run order."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock import corpus
from experiments.frontier_short_clock import prepare as previous


def schedule(cases):
    return schedule_cells(cases, solvers=corpus.SOLVERS, size=36)


def schedule_cells(cases, *, solvers, size):
    cells = sorted((r['case'],r['solver']) for r in cases)
    assert len(cells) == len(set(cells)) == size
    assert {solver for _,solver in cells} == set(solvers)
    counts = Counter()
    order = []
    for turn in range(9):
        for offset in range(len(cells)):
            i = (5 * turn + (offset if turn % 2 == 0 else len(cells)-1-offset)) % len(cells)
            name, solver = cells[i]
            mode = 'histogram' if (i+turn) % 9 in (2, 6) else 'native'
            key = name, solver, mode
            order.append((name, solver, counts[key], mode, 'profile' if mode == 'histogram' else 'native'))
            counts[key] += 1
    assert all((counts[n,s,'native'], counts[n,s,'histogram']) == (7,2) for n,s in cells)
    return order


def manifest(directory):
    return previous.manifest(directory, guest_path=HERE.parent/'frontier_fill_clock/guest.py',
                             clock_schedule=schedule, include_order=True, registered_solvers=corpus.SOLVERS)


def prepare(registered_files, directory, output):
    return previous.prepare(registered_files, directory, output, build_manifest=manifest)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('registered_files', 'archive', 'registration'):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        corpus.export(directory)
        args.registration.write_bytes(previous.encoded(prepare(args.registered_files, directory, args.archive)))
