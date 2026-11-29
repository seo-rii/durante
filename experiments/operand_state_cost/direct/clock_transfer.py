"""Apply the seven published connectivity clocks to the six additional solver/input pairs."""
import json
import tarfile
from statistics import median

from replay_direct import HERE, TRANSFER, replay
from replay_cost import PRIOR
from model import predict


def journal(folder):
    with tarfile.open(folder / "evidence" / "guest.tar.gz") as archive:
        return [json.loads(line) for line in archive.extractfile("output/trials.jsonl")]


def transfer():
    # Reconstruct the per-arm CPU medians and verify all terminal/live features first.
    verified = replay()
    with tarfile.open(PRIOR / "evidence" / "guest.tar.gz") as archive:
        prices = json.load(archive.extractfile("output/fit.json"))
    rows = journal(HERE)
    cells = []
    for cell in verified["cells"]:
        if cell["group"] != "transfer":
            continue
        problem, solver = cell["graph"], cell["solver"]
        runs = [r for r in rows if (r["graph"], r["solver"], r["arm"]) == (problem, solver, "candidate")]
        assert sorted(r["rep"] for r in runs) == list(range(4))
        features = {k: median(r["features"][k] for r in runs) for k in runs[0]["features"]}
        estimates = predict(prices, features)
        native_ns = [r["native"]["cpu_ns"] for r in cell["runs"]]
        actual = cell["median_cpu_ns"]["native"]
        assert median(native_ns) == actual > 0
        cells.append(dict(problem=problem, solver=solver, native_ns=native_ns, median_ns=actual,
                          estimates_ns=estimates, errors={k: ns / actual - 1 for k, ns in estimates.items()}))
    assert [(c["problem"], c["solver"]) for c in cells] == list(TRANSFER)
    return cells


if __name__ == "__main__":
    cells = transfer()
    print("| Problem / solver | Native median ms (min–max) | Cycles + bytes ms | Signed error |")
    print("|---|---:|---:|---:|")
    for c in cells:
        ms = [v / 1e6 for v in c["native_ns"]]
        clock = "fitted_cycles_bytes"
        print(f'| {c["problem"]} / {c["solver"]} | {c["median_ns"]/1e6:.2f} ({min(ms):.2f}–{max(ms):.2f})'
              f' | {c["estimates_ns"][clock]/1e6:.2f} | {c["errors"][clock]:+.1%} |')
    print()
    print("| Published model | Within ±20% | Median absolute error | Worst absolute error |")
    print("|---|---:|---:|---:|")
    for name in cells[0]["errors"]:
        errors = [abs(c["errors"][name]) for c in cells]
        print(f"| {name} | {sum(e <= .2 for e in errors)}/{len(errors)} | {median(errors):.1%} | {max(errors):.1%} |")
