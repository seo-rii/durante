"""Run a registered size ladder on one hardware thread with five native and three counted trials."""
from collections import Counter
import json
from pathlib import Path
import signal


def schedule(cases):
    cells = sorted((entry["case"], entry["solver"]) for entry in cases)
    assert len(set(cells)) == len(cells) == 18
    order = []
    repetitions = Counter()
    for round_index in range(8):
        offset = (5 * round_index) % len(cells)
        positions = list(range(offset, len(cells))) + list(range(offset))
        if round_index % 2:
            positions.reverse()
        for i in positions:
            case, solver = cells[i]
            counted = (i + round_index) % 8 in (1, 4, 6)
            mode, arm = ("both", "candidate") if counted else ("native", "native")
            key = case, solver, mode
            order.append((case, solver, repetitions[key], mode, arm))
            repetitions[key] += 1
    assert all(repetitions[case, solver, "native"] == 5 and repetitions[case, solver, "both"] == 3
               for case, solver in cells)
    return order


def main():
    import prior_guest
    from study import encoded

    root = Path.cwd()
    plan = json.loads((root / "panel.json").read_bytes())
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    prior_guest.RUNTIME = root / "client-b"
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for index, (case, solver, rep, mode, arm) in enumerate(schedule(plan["cases"])):
            row = prior_guest.trial(index, case, solver, rep, mode, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
