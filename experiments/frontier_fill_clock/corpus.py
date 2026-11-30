"""New minimum-coin searches bracketed by the historical initialization controls."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.frontier_short_clock.corpus import make_case, write_cases

TARGET = 196_603
SCALES = (3, 15, 39)
FAMILIES = {
    "two-coin": (29, 127, 8_191, 65_521, 98_301, 98_302),
    "lattice": (1_024, 3_072, 5_120, 11_264, 12_288, 12_283),
    "scattered": (13, 211, 911, 2_099, 8_209, 12_283),
    "compact": (1, 9, 37, 79, 149, 283),
}


def cases():
    return [make_case(f"fill-{name}-x{scale}", "holdout", name, TARGET, coins, scale)
            for name, coins in FAMILIES.items() for scale in SCALES]


def export(directory):
    write_cases(directory, cases())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    export(parser.parse_args().directory)
