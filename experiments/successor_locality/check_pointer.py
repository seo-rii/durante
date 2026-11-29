"""Reconstruct the registered pointer loop's address samples from graph bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
LOOP_OFFSET = 0x3d28


def reference(stdin, period):
    values = iter(map(int, stdin.split()))
    n, q = next(values), next(values)
    successor = [next(values) - 1 for _ in range(n)]
    loads = 0
    first = None
    far = [0] * 16  # All possible four-byte-aligned array positions in a 64-byte line.
    pairs = 0
    for _ in range(q):
        vertex, remaining = next(values) - 1, next(values)
        if not 0 <= remaining <= n:
            raise ValueError("input reaches the separate long-step loop")
        while remaining:
            phase = loads % period
            if phase == 0:
                first = vertex
            elif phase == 1:
                pairs += 1
                for shift in range(16):
                    far[shift] += abs((first + shift) // 16 - (vertex + shift) // 16) > 1
            vertex = successor[vertex]
            remaining -= 1
            loads += 1
    if next(values, None) is not None:
        raise ValueError("unexpected successor input trailer")
    return loads, pairs, set(far)


def check(artifact, evidence):
    policy = json.loads((HERE / "protocol.json").read_bytes())
    output = {}
    with tarfile.open(artifact) as source, tarfile.open(evidence) as observations:
        for key, spec in policy["inputs"].items():
            stdin = source.extractfile("inputs/" + key).read()
            if hashlib.sha256(stdin).hexdigest() != spec["stdin"]:
                raise ValueError(f"wrong {key} input")
            loads, pairs, far = reference(stdin, policy["period"])
            observed = []
            for rep in range(policy["repetitions"]):
                name = f"output/samples/{key}-pointer-{rep}.json"
                sample = json.load(observations.extractfile(name))
                site, = [s for s in sample["sites"] if s["offset"] == LOOP_OFFSET]
                if site["loads"] != loads or site["pairs"] != pairs or site["far_pairs"] not in far:
                    raise ValueError(f"pointer counts differ from the exact input walk: {name}")
                observed.append(site["far_pairs"])
            output[key] = dict(loads=loads, pairs=pairs, possible_far_pairs=sorted(far),
                               observed_far_pairs=observed)
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("payload", type=Path)
    cli.add_argument("observations", type=Path)
    args = cli.parse_args()
    print(json.dumps(check(args.payload, args.observations), indent=2))
