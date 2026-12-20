"""Repeat all native limits with contradictory full work measurements, plus the maximum controls."""
from . import default_model as model, trial_grid_recheck as recheck, trial_window_replay as replay
from collect import require


CONFLICTS_SHA256 = "3c927fe102650c4f6bf48d9acf5285824477bf8d56c0a35576cee76a86d53218"
GRIDS = {"fractions": [4, 256], "keyslots": [16, 256]}


def verify(conflicts):
    """Reconstruct the schedule from every original conflict before comparing the second run."""
    require(model.fingerprint(conflicts) == CONFLICTS_SHA256, "different original conflicts")
    grids = {}
    for row in conflicts:
        for case in (*row["passed"], *row["timed_out"]):
            grids.setdefault(case.split("/", 1)[0], set()).add(row["ms"])
    for problem, batch, _ in replay.panels(grids):
        grids[problem].add(max(batch.deadlines))
    require({k: sorted(v) for k, v in grids.items()} == GRIDS, "different repeat selection")


if __name__ == "__main__":
    recheck.capture(replay.arguments(__doc__, register=False), dict(grids=GRIDS))
