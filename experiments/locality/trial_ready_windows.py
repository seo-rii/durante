"""Bind four common intermediate deadlines to the same four target-ready problems."""
from . import (default_model as model, revision, trial_links_grid, trial_ready, trial_routing_sum,
               trial_window_replay as replay)
from collect import require

BATCHES = (trial_links_grid.BATCH, trial_routing_sum.BATCH)
DEADLINES = (12, 20, 24, 28, 256)
REGISTRATION = model.HERE / "ready-windows-requests.json.gz"
REQUESTS_SHA256 = "39353ab983c33a3e30619cd0782b9d7ff27eba0dec6b900ee983263d8660185b"


def selection():
    return dict(grids={problem: list(DEADLINES) for batch in BATCHES for problem in batch.studies})


def registered():
    data = revision.read(REGISTRATION)
    require(model.fingerprint(data) == REQUESTS_SHA256, "different ready window registration")
    selected = data["selection"]
    require(model.exact_object(selected, selection()), "different ready window plan")
    return selected, replay.checked_specs(selected, data["requests"], sources=BATCHES)


def main():
    args = replay.arguments(__doc__, register=True)
    if args.prepare or args.register:
        replay.register_requests(args, selection(), REQUESTS_SHA256, sources=BATCHES)
    else:
        replay.check_capture(args, *registered(), sources=BATCHES, server=trial_ready.SERVER)


if __name__ == "__main__":
    main()
