"""Check signed links and two new decision tree layouts using the same worker clock."""
from dataclasses import replace
from functools import partial

from . import (branch_layout, row_origins, trial_automaton as automaton, trial_entry as entry,
               trial_feedback, trial_row_total, trial_v15r1)
from collect import require

CLIENTS = dict(base=trial_row_total.CLIENTS["plus"],
               plus="084bd098050deb35d651f97d8a697e2046c34f27483fec542d654b75b0cb8544")
PANELS = {k: replace(v, clients=CLIENTS) for k, v in trial_row_total.PANELS.items()}
PANELS["branches"] = replace(
    row_origins.PANEL, clients=CLIENTS,
    registration="41b7999363d87d72095c75a49003f9dda9c94d1203c40276dc03e94650f3fa29",
    prepare=partial(trial_feedback.prepare, group="branch-layout", study=branch_layout))
PINS = {
    "paired": {
        0: "1c6a6c99d11a905d2c78ad70823c5c0c4105d6cbacf17b4241cb2b0e1d83e152",
        3: "55076597666bc0682f377e15ecd490e88c1cbb37163e01349dbb160b5af2179f",
    },
    "codebook": {
        1: "2ee9405f7dd76224b308a722eedfbff274ed2ca153e2087a24c4b3ec7edaa69c",
        2: "3f63284f99f8f29a6b4e4bba7a6c4225eca21313882ff68b566c77b69ffea492",
    },
    "walk": {
        1: "99a16811b4dc5f5e251a116a16661cfb7e89c17322552b6b02439d945d1457b0",
        2: "1b71ba5f1e6905415fc5ff4f2ccaff49ee9c1c6bac08e6cd117e41aca256294a",
    },
    "transfer": {
        1: "0a7be90c06437d35ba2d297b38f0dab90e4ec1cc1087d0c4c306fca474612403",
        2: "6c1d440505547238a14e042d5bb575c2342dbdb0c65ebd2637734e5fc2bcd1bb",
    },
    "roads": {
        1: "6da8e486f3519097bf6af6f77f98782d839b685dd1908bd32754adcaf5e0e15e",
        2: "0ab773fd3db23fae6a92c9d60e531524cada4f1f3123ba4c8937b971cc141a9c",
    },
    "transducer": {
        1: "76e434fb9e69a93bea1eb4e41997ac8520c3af69b4ceb49294f054b407090c5c",
        2: "40d7762f5a22f0565ec7e9e8788235b43399bb4217b2b5dcc22b7c8630d84dfe",
    },
    "scales": {
        1: "eed74a5b30c57d347f5e751afbe88caf0b9c01f46531a2219139bc1d2c663624",
        2: "68381a42676c89ab40b56426be7eaec8608255aae63b5cd8345be8260fb30f2b",
    },
    "controls": {
        1: "9f17a9e05e94ba6c9c9ad117fbabfd70ae688c82f14f5a2ef6ab18b3d3038eab",
        2: "526f89b8bb8d6b9336d7194e5ae7e46e369392bfb3106e329b55db7e4502ba44",
    },
    "branches": {
        1: "e32fe8f2e0c9d6c26a0f9819b6a93b49c95f37f0f1603cf56b191c0850f1ace1",
        2: "0ec1cec8819cd240099f05640a5a96fdf6de11781d0e16e78e80d83cb6b3a045",
    },
}
read = partial(trial_feedback.read, archive="tree-rows", pins=PINS, panels=PANELS)


def cases(key):
    if key != "branches":
        return trial_row_total.cases(key)
    rows = [dict(name=r["case"], binary=r["binary_sha256"], stdin=r["input_sha256"],
                 stdout=r["expected_sha256"]) for r in trial_v15r1.packets("branches")]
    rows.sort(key=lambda r: r["name"])
    require(entry.model.fingerprint(rows) == PANELS[key].registration, "different branch cases")
    return rows


def score(*, panels=PANELS, reader=read):
    report = trial_row_total.score(panels=panels, reader=reader)
    report["branches"] = automaton.evaluate(
        panels["branches"], partial(reader, "branches"), cases("branches"),
        partial(trial_row_total.contrasts, name="branch-layout", study=branch_layout))
    return report


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
