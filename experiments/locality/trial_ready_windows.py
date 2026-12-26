"""Bind four common intermediate deadlines to the same four target-ready problems."""
from . import (default_model as model, revision, trial_links_grid, trial_ready, trial_routing_sum,
               trial_window_replay as replay)
from collect import require

BATCHES = (trial_links_grid.BATCH, trial_routing_sum.BATCH)
DEADLINES = (12, 20, 24, 28, 256)
REGISTRATION = model.HERE / "ready-windows-requests.json.gz"
REQUESTS_SHA256 = "39353ab983c33a3e30619cd0782b9d7ff27eba0dec6b900ee983263d8660185b"


def selection(sources=BATCHES):
    return dict(grids={problem: list(DEADLINES) for batch in sources for problem in batch.studies})


def load(sources, archive, digest):
    data = revision.read(archive)
    require(model.fingerprint(data) == digest, "different ready window registration")
    selected = data["selection"]
    require(model.exact_object(selected, selection(sources)), "different ready window plan")
    return selected, replay.checked_specs(selected, data["requests"], sources=sources)


def registered():
    return load(BATCHES, REGISTRATION, REQUESTS_SHA256)


def run(description, sources, archive, digest):
    args = replay.arguments(description, register=True)
    if args.prepare or args.register:
        replay.register_requests(args, selection(sources), digest, sources=sources)
    else:
        replay.check_capture(args, *load(sources, archive, digest), sources=sources, server=trial_ready.SERVER)


def main():
    run(__doc__, BATCHES, REGISTRATION, REQUESTS_SHA256)


if __name__ == "__main__":
    main()
