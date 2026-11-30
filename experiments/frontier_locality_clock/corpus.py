"""Cross address spacing with denomination order in matched breadth-first searches."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.frontier_short_clock.corpus import make_case, write_cases

TARGET = 180_061
SCALES = (2, 11, 41)
NARROW = (2, 18, 74, 202, 504, 844)
WIDE = (2, 86, 722, 1_778, 9_558, 19_954)
FAMILIES = {
    "narrow-forward": NARROW,
    "narrow-reverse": NARROW[::-1],
    "wide-forward": WIDE,
    "wide-reverse": WIDE[::-1],
    "narrow-reachable": (*NARROW[:-1], NARROW[-1] + 1),
    "wide-reachable": (*WIDE[:-1], WIDE[-1] + 1),
}


def cases():
    return [make_case(f"locality-{family}-x{scale}", "holdout", family, TARGET, coins, scale)
            for family, coins in FAMILIES.items() for scale in SCALES]


def export(directory):
    write_cases(directory, cases())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    export(cli.parse_args().directory)
