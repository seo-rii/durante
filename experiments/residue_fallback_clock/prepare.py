"""Register the fallback holdouts with the original residue ELF and histogram."""
import argparse
from functools import partial
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock.prepare import schedule_cells
from experiments.frontier_short_clock import prepare as historical
from experiments.residue_fallback_clock.corpus import export

schedule = partial(schedule_cells, solvers=("residue",), size=12)
manifest = partial(historical.manifest, guest_path=HERE.parent / "frontier_fill_clock/guest.py",
                   clock_schedule=schedule, include_order=True, registered_solvers=("residue",))
prepare = partial(historical.prepare, build_manifest=manifest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("registered_files", "archive", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        export(root)
        args.registration.write_bytes(historical.encoded(prepare(args.registered_files, root, args.archive)))
