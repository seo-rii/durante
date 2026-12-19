"""Score the SIMD and threaded worker holdout without refitting its prices."""
import json
from collections import Counter

from . import contest, default_model as model, independent, revision, transfer_limits, validation
from collect import require


INPUTS = model.HERE / "parallel64.jsonl"


def load(path=INPUTS):
    meta, rows = model.native.load(path, "parallel")
    requested = revision.engine()
    require("v14" not in meta and meta["clock"] is True and meta["client_options"] == ["-rep_bytes"]
            and all(meta[k] == requested[k] for k in ("client", "drrun", "core")), "different holdout client")
    # The common loader also supports earlier captures without activity.
    # Every observation in this holdout must be usable by the frozen model.
    for row in rows:
        require("rep_locality" in row, "missing REP locality")
        independent.validate_activity(row, model.NEW_SOURCE)
    prior = [*model.training()[1], *independent.load(validation.INPUTS)[1], *contest.read(),
             *model.controls(model.read_model()["engine"]).values()]
    # Also check the fresh limit studies. A reused family alone would be
    # enough to disqualify this panel from a held-out-by-problem comparison.
    prior.extend(transfer_limits.validate(revision.read(transfer_limits.ARCHIVE)))
    requests = {cell["request_sha256"] for r in prior for cell in r.get("limits", [])}
    for key in model.IDENTIFIERS:
        seen = {r[key] for r in prior if key in r}
        require(seen.isdisjoint(r[key] for r in rows), "overlap with prior " + key)
    require(requests.isdisjoint(r["request_sha256"] for r in rows), "reused request")
    require(Counter(r["language"] for r in rows) == {"CPP20": 32, "RUST2024": 32}
            and Counter(r["problem"].split("-", 1)[0] for r in rows) == {"simd": 32, "thread": 32},
            "unexpected holdout mix")
    return [dict(r, category=r["problem"].split("-", 1)[0], reference="aonohako_wait_rusage") for r in rows]


def score():
    return validation.compare(load(), validation.candidates())["aonohako_wait_rusage"]


if __name__ == "__main__":
    print(json.dumps(score(), indent=2))
