"""Generate 240 fresh inputs without changing the earlier 100-case registration."""

import argparse
from itertools import chain
from pathlib import Path
import sys
import tempfile

import native
import managed
from register import verified
from contest_long_native.corpus import export_cases


HERE = Path(__file__).resolve().parent
NAMESPACE = "durante-contest-confirmation-expanded-v1"
MANIFEST = HERE / "expanded-manifest.json"

# Include changed aspect ratios and denomination counts at similar scales to
# separate changes in problem shape from changes in the amount of input.
NATIVE_SIZES = (
    {
        "lcs": ((3328, 7168), (9472, 11776), (15104, 19968), (21888, 24192)),
        "convolution": ((7680, 8960), (14848, 16896), (30208, 35584), (43776, 48640)),
        "grid": ((768, 1536), (1536, 2560), (3072, 4096), (3840, 4608)),
        "coins": ((196608, 53), (524288, 97), (1310720, 173), (2359296, 239)),
        "paths": ((3584, 3), (7680, 4), (11008, 4), (13952, 5)),
    },
    {
        "lcs": ((5376, 6400), (8448, 14592), (17664, 18560), (24064, 23360)),
        "convolution": ((6400, 10240), (13568, 19200), (31232, 38400), (42240, 47872)),
        "grid": ((1536, 768), (2560, 1536), (4096, 3072), (4608, 3840)),
        "coins": ((262144, 41), (524288, 151), (1310720, 227), (2359296, 167)),
        "paths": ((4736, 4), (7040, 5), (10496, 5), (12928, 6)),
    },
)


def native_cases():
    for batch, sizes in enumerate(NATIVE_SIZES):
        namespace = f"{NAMESPACE}/native/{batch + 1}"
        for _, problem, variant, language, source, data, answer in native.cases(
            namespace=namespace, sizes=sizes
        ):
            variant += batch * 4
            yield f"expanded-native-{problem}-{variant}", problem, variant, language, source, data, answer


def managed_cases():
    sizes = {}
    for language, problems in managed.SOLVERS.items():
        for index, problem in enumerate(problems):
            count = 14 if index == 0 else 13
            first, last = managed.SIZES[problem][0], managed.SIZES[problem][-1]
            sizes[language, problem] = tuple(
                tuple(a + (b - a) * point // (count - 1) for a, b in zip(first, last, strict=True))
                for point in range(count)
            )
    for name, *row in managed.cases(namespace=f"{NAMESPACE}/managed", sizes=sizes):
        yield f"expanded-{name}", *row


def cases():
    return chain(native_cases(), managed_cases())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="write inputs and oracles to a new directory")
    parser.add_argument("--verify", action="store_true", help="build every solver and verify exact stdout")
    args = parser.parse_args()
    if args.export:
        args.export.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        rows = cases()
        if args.verify:
            rows = verified(rows, Path(tmp))
        manifest = export_cases(args.export, rows)
    if (args.verify or args.export) and manifest != MANIFEST.read_bytes():
        raise ValueError("expanded cases differ from the frozen registration")
    if args.export:
        (args.export / "manifest.json").write_bytes(manifest)
    else:
        sys.stdout.buffer.write(manifest)


if __name__ == "__main__":
    main()
