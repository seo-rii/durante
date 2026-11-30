"""Measure each short frontier input in eleven rotated passes on the pinned guest."""
from collections import Counter
import json
from pathlib import Path
import signal


def schedule(cases):
    names = sorted(row["case"] for row in cases)
    assert len(names) == len(set(names)) == 16
    order = []
    repeats = Counter()
    for turn in range(11):
        offset = 5 * turn % len(names)
        positions = list(range(offset, len(names))) + list(range(offset))
        if turn % 2:
            positions.reverse()
        for i in positions:
            mode = "histogram" if (turn + i) % 11 in (2, 7) else "native"
            name = names[i]
            order.append((name, "frontier", repeats[name, mode], mode,
                          "profile" if mode == "histogram" else "native"))
            repeats[name, mode] += 1
    assert all((repeats[name, "native"], repeats[name, "histogram"]) == (9, 2) for name in names)
    return order


def main():
    import loop_guest
    import prior_guest
    from study import encoded

    plan = json.loads(Path("panel.json").read_bytes())
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for i, (name, solver, rep, mode, arm) in enumerate(schedule(plan["cases"])):
            if mode == "native":
                row = prior_guest.trial(i, name, solver, rep, mode, plan)
            else:
                row = loop_guest.profiled_trial(i, name, solver, rep, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
