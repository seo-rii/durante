"""Run the registered native and loop-profile schedule on a single Milan hardware thread."""
import json
from pathlib import Path
import signal

import loop_guest
import prior_guest
from study import encoded


def main():
    plan = json.loads(Path("panel.json").read_bytes())
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for i, (name, solver, rep, mode, arm) in enumerate(plan["order"]):
            if mode == "histogram":
                row = loop_guest.profiled_trial(i, name, solver, rep, plan)
            else:
                assert mode == "native"
                row = prior_guest.trial(i, name, solver, rep, mode, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
