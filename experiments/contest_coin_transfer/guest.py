"""Rotate three fixed solvers across four coin inputs for five native and three counted launches each."""
from collections import Counter
import json
from pathlib import Path


def schedule(cases=None):
    if cases is None:
        cases = json.loads(Path("panel.json").read_bytes())["cases"]
    cells = sorted((case["case"], case["solver"]) for case in cases)
    assert len(cells) == len(set(cells)) == 12
    counts = Counter()
    order = []
    for rep in range(8):
        start = (5 * rep) % len(cells)
        positions = list(range(start, len(cells))) + list(range(start))
        if rep % 2:
            positions.reverse()
        for i in positions:
            case, solver = cells[i]
            mode, arm = ("both", "candidate") if (i + rep) % 8 in (1, 4, 6) else ("native", "native")
            key = case, solver, mode
            order.append((case, solver, counts[key], mode, arm))
            counts[key] += 1
    assert all(counts[c, s, "native"] == 5 and counts[c, s, "both"] == 3 for c, s in cells)
    return order
