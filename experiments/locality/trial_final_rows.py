"""Measure the original and final clients side by side, keeping the worker clock fixed."""
from dataclasses import replace
from functools import partial

from . import (row_origins, trial_entry as entry, trial_feedback, trial_loop_rows, trial_rows,
               trial_tree_rows)
from collect import require

CLIENTS = dict(base=trial_rows.CLIENTS["base"], plus=trial_loop_rows.CLIENTS["plus"])
PANELS = {k: replace(v, clients=CLIENTS) for k, v in trial_loop_rows.PANELS.items()}
PINS = {
    "paired": {
        0: "f5a95db90439d517bf0f521f88eaefdf6d561fd4f9d310e695a6d325c0a62803",
        3: "42c7a9d9ab6faf6b357e529134559a86c8fbacc2a5d4ca3072ed065a94d59d7d",
    },
    "branches": {
        1: "79429b084dd5a8a9ad1d0efc84bd0adb2000aaab685c1e8bb5883866d7db1d9b",
        2: "2a8968888d106560ccedb265347d480e4b20658978dd8e8069570a4a5a9c658c",
    },
    "codebook": {
        1: "47ed0e7ed315622ee1d9359fb23f0a710fd50576b70258320753e619dbd15b3c",
        2: "75881bdef97f52a96adf682bb691bdb3a945c153ce4912ee7c7440095a7a7ebc",
    },
    "walk": {
        1: "979874d8899d924afab3688ed6de24fbb00c49c1cb170b7bd940ead031a6fe8c",
        2: "0246daaa9718a28a845e2c6f193b4d422d884fae284f73136f4ff4bbdac196d7",
    },
    "transfer": {
        1: "01b5b22b4a15ed1e66e50d232e5dd96b199db326b72c6f0ee367d39090f44b8f",
        2: "13de66a7cc979e72186dd621fe510093897550e10989d9d6fd13b0473cff7eb5",
    },
    "roads": {
        1: "535ab64a06ba18ca21e07195202f4245feba448f35f01c470f6d225b483c1ff5",
        2: "3c18488ccfc5ca4aa33085f8e33727e0972ccf59626079257a99547b88fd1cce",
    },
    "transducer": {
        1: "9572c736c13157de6eb806f3c7a8fc8b8fc8352251885a9ce3526a819a954f22",
        2: "e3531c6d4df0950a506b2bb8817367809b9740459b97e80ccf515ccd408dc243",
    },
    "scales": {
        1: "8d74d29960c9bfc5a2d3048ffa412f6949961e1d178a4be74c5958d3bd92a510",
        2: "a2a7db1299ea8c364e2096ef3416fea12c019888eb4effb44dd63e2af75b6a99",
    },
    "controls": {
        1: "e497e3ad1fcaa3ec44134d1020905811a54f876438b4a0e6d99c8b9a5c635182",
        2: "4c6ce42c8574524b545f7cddb10b3f633346f31e544d5e9b9cf18d89b1f44718",
    },
}
read = partial(trial_feedback.read, archive="final-rows", pins=PINS, panels=PANELS)
cases = trial_tree_rows.cases
score = partial(trial_tree_rows.score, panels=PANELS, reader=read)


def additional():
    """Two metered passes per client and eight surrounding native runs on each CPU."""
    frozen = entry.model.read_model()
    totals = dict.fromkeys(CLIENTS, 0)
    native = 0
    times, breakdown = {}, {}
    for key, panel in PANELS.items():
        if key == "paired":
            continue
        specs = cases(key)
        runs = {cpu: read(key, cpu) for cpu in panel.cpus}
        require(len({(r["meta"]["machine"], r["meta"]["kernel"]) for r in runs.values()}) == 1,
                "different control hosts")
        check = row_origins.checked if key in ("controls", "walk", "scales") else entry.checked
        groups = {cpu: check(d, cpu, specs, frozen, panel) for cpu, d in runs.items()}
        rows = row_origins.timings(groups)
        require(times.keys().isdisjoint(rows), "repeated control input")
        times.update(rows)
        breakdown[key] = row_origins.summary(rows.values())
        for g in groups.values():
            for arms in g.values():
                native += sum(arms["native"])
                for arm in CLIENTS:
                    totals[arm] += sum(row["cpu_ns"] for row in arms[arm])
    return dict(cases=len(times), timings=row_origins.summary(times.values()), panels=breakdown,
                native_cpu_ns=native, metered_cpu_ns=totals,
                mean_over_native={arm: 4 * t / native for arm, t in totals.items()})


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
