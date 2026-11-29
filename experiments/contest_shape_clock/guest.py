"""Interleave eight rounds of registered native and combined trials on one hardware thread."""
from collections import Counter
import json
from pathlib import Path


def schedule(cases=None):
    # The unchanged checkpoint-cost driver imports this module as paired.py.
    if cases is None:
        cases = json.loads(Path("panel.json").read_bytes())["cases"]
    cells = sorted((case["case"], case["solver"]) for case in cases)
    assert cells and len(cells) == len(set(cells))
    order = []
    counts = Counter()
    for repetition in range(8):
        offset = (5 * repetition) % len(cells)
        positions = list(range(offset, len(cells))) + list(range(offset))
        if repetition % 2:
            positions.reverse()
        for index in positions:
            case, solver = cells[index]
            counted = (index + repetition) % 8 in (1, 4, 6)
            mode, arm = ("both", "candidate") if counted else ("native", "native")
            key = case, solver, mode
            order.append((case, solver, counts[key], mode, arm))
            counts[key] += 1
    assert all(counts[c, s, "native"] == 5 and counts[c, s, "both"] == 3 for c, s in cells)
    return order
