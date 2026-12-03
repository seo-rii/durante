"""Run the registered native targets and reference bookends on the same pinned thread."""
import argparse
import json
from pathlib import Path
import signal

import prior_guest
from study import encoded


def main(phase):
    if not __debug__:
        raise RuntimeError("run the registered guest with assertions enabled")
    plan = json.loads(Path("panel.json").read_bytes())
    order = plan["orders"][phase]
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    platform["phase"] = phase
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for index, (case, solver, rep, mode, arm) in enumerate(order):
            if mode != "native":
                raise ValueError("the native reference panel requires uninstrumented processes")
            row = prior_guest.trial(index, case, solver, rep, mode, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("primary", "repeat", "cross"))
    main(cli.parse_args().phase)
