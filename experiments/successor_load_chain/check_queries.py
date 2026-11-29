"""Check the two registered optimized executables on small graphs using binary doubling."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent


def cases():
    rng = random.Random(20261129)
    for n in (1, 2, 5, 17):
        edges = [rng.randrange(n) for _ in range(n)]
        powers = [edges]
        for _ in range(63):
            half = powers[-1]
            powers.append([half[half[v]] for v in range(n)])
        for count in (0, 1, 3, 4, 9):
            queries = [(rng.randrange(n), rng.choice((0, 1, 2, n+4, 2**64-1, rng.randrange(2**64)))) for _ in range(count)]
            answer = []
            for v, steps in queries:
                for bit, table in enumerate(powers):
                    if steps & 1 << bit:
                        v = table[v]
                answer.append(f"{v+1}\n")
            body = f"{n} {count}\n" + " ".join(str(e+1) for e in edges) + "\n"
            yield (body + "".join(f"{v+1} {s}\n" for v, s in queries)).encode(), "".join(answer).encode()


def check(path):
    enrolled = json.loads((HERE/"registration.json").read_bytes())
    if hashlib.sha256(path.read_bytes()).hexdigest() != enrolled["archive_sha256"]:
        raise ValueError("wrong executable package")
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(path) as src:
        for name in ("walk1", "walk4"):
            target = Path(tmp)/name
            target.write_bytes(src.extractfile("bin/"+name).read())
            target.chmod(0o700)
            for stdin, want in cases():
                if subprocess.check_output([target], input=stdin, timeout=2) != want:
                    raise ValueError(f"{name} differs from the doubling oracle")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("payload", type=Path)
    check(cli.parse_args().payload)
    print("Both registered solvers match 20 small cases, including short groups and 64-bit query lengths.")
