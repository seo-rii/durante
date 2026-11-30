"""Register a balanced slice of the locality panel for measuring a fused observer's CPU."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LOCALITY = HERE.parents[1]
sys.path.insert(0, str(LOCALITY.parents[1]))
from experiments.frontier_locality_clock import corpus, prepare as locality
from experiments.frontier_short_clock import prepare as previous

# In inventory order, assign the narrow groups to successive scales and rotate
# the wide groups once. Both widths and all three scales have equal weight.
SELECTION = ("narrow-forward-x2", "narrow-reverse-x11", "narrow-reachable-x41",
             "wide-forward-x11", "wide-reverse-x41", "wide-reachable-x2")
MODES = ("native", "histogram", "locality", "single_pass")
SINGLE = "profile/libfrontier_single_pass.so"
SINGLE_SHA = "c9beaa0f733599f929f7d1c6c53913a62d2d26eca90981861a793b5a8a32ffb8"


def export(directory):
    rows = {c['case']: c for c in corpus.cases()}
    corpus.write_cases(directory, [rows['locality-' + suffix] for suffix in SELECTION])


def schedule(cases):
    names = [r['case'] for r in cases]
    assert names == ['locality-' + name for name in SELECTION]
    order = []
    for rep in range(5):
        for arm in range(4):
            for offset in range(6):
                index = (rep + (offset if (rep + arm) % 2 == 0 else 5 - offset)) % 6
                mode = MODES[(index + arm + rep) % 4]
                order.append((names[index], 'frontier', rep, mode, mode))
    assert len(set(order)) == len(order) == 120
    assert set(Counter((r[0], r[3]) for r in order).values()) == {5}
    return order


def manifest(directory):
    reg, external, contents = previous.manifest(directory, guest_path=HERE / 'guest.py', clock_schedule=schedule,
                                                include_order=True)
    external[locality.LOCALITY_CLIENT] = locality.LOCALITY_CLIENT_SHA256
    external[SINGLE] = SINGLE_SHA
    for name in ('observation.py', 'combined_report.py'):
        contents[name] = (LOCALITY / name).read_bytes()
    hashes = {**external, **{k:previous.digest(v) for k,v in contents.items()}}
    reg['files'] = [dict(file=k, sha256=v) for k,v in sorted(hashes.items())]
    return reg, external, contents


def prepare(registered_files, directory, output):
    return previous.prepare(registered_files, directory, output, build_manifest=manifest)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('registered_files', 'archive', 'registration'):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        directory = Path(scratch)
        export(directory)
        args.registration.write_bytes(previous.encoded(prepare(args.registered_files, directory, args.archive)))
