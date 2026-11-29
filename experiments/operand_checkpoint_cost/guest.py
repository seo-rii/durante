"""Run paired v13-client trials using the original static targets and runner."""
import json
from pathlib import Path
import signal

import prior_guest
from paired import schedule
from study import encoded


def main():
    root = Path.cwd()
    plan = json.loads((root / "panel.json").read_bytes())
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for i, (graph, solver, rep, mode, arm) in enumerate(schedule()):
            prior_guest.RUNTIME = root / {"reference": "client-a", "candidate": "client-b", "native": "runtime"}[arm]
            row = prior_guest.trial(i, graph, solver, rep, mode, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
