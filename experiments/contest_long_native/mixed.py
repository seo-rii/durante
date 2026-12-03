"""Reproduce the 40 longer native and 60 managed submissions in the mixed holdout."""

import argparse
from pathlib import Path
from random import Random
import sys

import corpus as native


HUNDRED = native.HERE.parent / "contest_hundred"
sys.path.insert(0, str(HUNDRED))
sys.path.insert(0, str(HUNDRED.parent))
from contest_hundred import corpus as managed


SEED_NAMESPACE = "durante-contest-long-native-mixed-hundred-v1"
# Both smaller and larger workloads are present within every native problem.
SIZES = {
    "lcs": ((17500, 20500), (23100, 26700), (19700, 21300), (23900, 29100),
            (18700, 22500), (25500, 27000), (20900, 23600)),
    "convolution": ((36400, 40700), (50600, 57500), (38700, 41800), (53100, 55200),
                    (37000, 43000), (55600, 56700), (44300, 48000)),
    "grid": ((4041, 4489), (4629, 5301), (4150, 4540), (4740, 5200), (4273, 4641), (4801, 5257)),
    "coins": ((2010000, 193), (2860000, 291), (2130000, 197), (2980000, 287),
              (2220000, 205), (3050000, 277), (2490000, 237)),
    "paths": ((12100, 4), (14700, 5), (12610, 4), (15200, 5), (13120, 4), (15800, 5), (14200, 4)),
    "wall": ((645000, 410300), (910000, 479000), (700000, 430500), (950000, 491000),
             (765000, 445100), (985000, 500000)),
}


def cases():
    for problem, path in native.SOURCES.items():
        language = "CPP20" if path.endswith(".cpp") else "RUST2024"
        for variant, size in enumerate(SIZES[problem], 1):
            # Use a distinct identifier even when managed and native solvers share an algorithm name.
            name = f"native-{problem}-{variant}"
            rng = Random(f"{SEED_NAMESPACE}/{name}")
            data, expected = getattr(native, problem)(rng, *size)
            yield name, problem, variant, language, path, data, expected
    for problem, path in managed.SOURCES.items():
        lang = managed.LANGUAGES[Path(path).suffix]
        if lang in {"CPP20", "RUST2024"}:
            continue
        for variant in range(1, 6):
            name = f"{problem.replace('_', '-')}-{variant}"
            data, expected = managed.material(problem, variant - 1, SEED_NAMESPACE)
            yield name, problem, variant, lang, path, data, expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(exist_ok=False)
    result = native.export_cases(args.export, cases())
    if args.export:
        if result != (native.HERE / "mixed-manifest.json").read_bytes():
            raise ValueError("mixed inputs or outputs differ from their registration")
        (args.export / "manifest.json").write_bytes(result)
    else:
        sys.stdout.buffer.write(result)
