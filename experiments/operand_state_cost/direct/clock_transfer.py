"""Apply the seven published connectivity clocks to the six additional solver/input pairs."""
import json
import tarfile
from itertools import permutations
from statistics import median

from replay_direct import HERE, TRANSFER, replay
from replay_cost import PRIOR
from model import predict
from ordering import compare_pair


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
        ranges = {stat: {k: fn(r["features"][k] for r in runs) for k in features}
                   for stat, fn in (("low", min), ("high", max))}
        estimates = predict(prices, features)
        native_ns = [r["native"]["cpu_ns"] for r in cell["runs"]]
        actual = cell["median_cpu_ns"]["native"]
        assert median(native_ns) == actual > 0
        cells.append(dict(problem=problem, solver=solver, cell=(problem, solver), **ranges,
                          native_ns=native_ns, native_min=min(native_ns), native_max=max(native_ns), median_ns=actual,
                          estimates_ns=estimates, errors={k: ns / actual - 1 for k, ns in estimates.items()}))
    assert [(c["problem"], c["solver"]) for c in cells] == list(TRANSFER)
    return cells


def weighted_bound(cells):
    # The two sides have equal total weights, so any shared intercept cancels.
    # The integers were selected after seeing the six cells; this is a witness
    # about these observations, independent of the coefficients used by predict().
    by_solver = {c["solver"]: c for c in cells}
    left = [(27, by_solver["block8"]), (61, by_solver["radix"])]
    right = [(85, by_solver["block-myers"]), (3, by_solver["bundles"])]
    assert sum(w for w, c in left) == sum(w for w, c in right)
    for k in ("instructions", "movs", "stos", "cycles", "bytes"):
        assert sum(w * c["high"][k] for w, c in left) <= sum(w * c["low"][k] for w, c in right)
    left_min = sum(w * c["native_min"] for w, c in left)
    right_max = sum(w * c["native_max"] for w, c in right)
    return left_min, right_max, (left_min - right_max) / (left_min + right_max)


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
    labels = {
        "fixed_178282": "Fixed 178282 per million", "fixed_444139": "Fixed 444139 per million",
        "fitted_i": "Instructions", "fitted_cycles": "Static cycles", "fitted_bytes": "Operand bytes",
        "fitted_i_bytes": "Instructions + bytes", "fitted_cycles_bytes": "Static cycles + bytes",
    }
    assert set(labels) == set(cells[0]["errors"])
    for name, label in labels.items():
        errors = [abs(c["errors"][name]) for c in cells]
        print(f"| {label} | {sum(e <= .2 for e in errors)}/{len(errors)} | {median(errors):.1%} | {max(errors):.1%} |")

    print()
    print("| Nonnegative model | Fast / slow solver | Native ratio floor | Model ratio ceiling | Error lower bound |")
    print("|---|---|---:|---:|---:|")
    for fields in (("cycles", "bytes"), ("instructions", "movs", "stos", "cycles", "bytes")):
        pairs = (compare_pair(a, b, fields) for a, b in permutations(cells, 2) if a["native_max"] < b["native_min"])
        strongest = max((p for p in pairs if p is not None), key=lambda p: p["unavoidable_max_error_percent"], default=None)
        if strongest is not None:
            fast, slow = ("/".join(strongest[k]) for k in ("ac","tle"))
            print(f'| {" + ".join(fields)} | {fast} / {slow} | {strongest["observed_native_ratio_floor"]:.3f}'
                  f' | {strongest["nonnegative_prediction_ratio_ceiling"]:.3f} | {strongest["unavoidable_max_error_percent"]:.1f}% |')


    left, right, error = weighted_bound(cells)
    print(f"\nFour-cell witness: weighted native floor {left/1e6:.3f} ms, ceiling {right/1e6:.3f} ms,"
          f" unavoidable maximum error {error:.3%}.")
