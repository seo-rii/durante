"""Compare two row reuse histories at fixed working-set sizes and on compiled programs."""
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (feedback_walk, row_origins, trial_automaton as automaton, trial_counters,
               trial_entry as entry, trial_feedback, trial_record_walk, trial_table_loop)

CLIENTS = dict(base=trial_table_loop.CLIENTS["plus"],
               plus="cf10a6b0008b7e1ed6817dadcdc75ce68089e3ac9a852fffdc5a12e670463f68")
SCALES = "36c5d2ab725f1234886eebd6b29abed0d5c3a3d9e816ff51c6fb526a4e5d7af8"
PINS = {
    "paired": {
        0: "cb2c1d342dd6dadcab6ac0f6e6642edf58203241850e5283f961ec557032c633",
        3: "f80419aebedd515c577824faec816ed055bc7e1b036870639b3a091a30b8455e",
    },
    "transducer": {
        1: "f96597fa4abd344b40682aa800291282df7f15094cec19cd80530b9e8a525481",
        2: "1d5760bb58c699563f77fd90135a0e99af8d4d8a155a4c62c5b7ccbb16b58339",
    },
    "walk": {
        1: "320b3ac59e34d99e675f353c024be6a6b1a0a4e30487db16bbf444dcb88260eb",
        2: "112e43b1bbecfb43da0c32a833bf67cc0ad606d89609459fb398d0572499e44b",
    },
    "roads": {
        1: "04b4deb1343d5ec96889d2fcf4be43ba425c5e15f2ca337832ae308e2518a18c",
        2: "a338ad5298e80da13494e11e86c2706d25f3d8916c6269b01e41dfbaf3f87233",
    },
    "transfer": {
        1: "acfbd1a07f4e3ea28cd3ba5a9c606624887f5ec82b63b77808614dffd11d3c37",
        2: "d253af259bd796b9e05c82110e48c18ef74724b999b742b4deb76273b62ba8c2",
    },
    "scales": {
        1: "96716c20adc8fe9f3f74250612a451ddecf7db5e1f1bf7fca8b5ea605b260d7e",
        2: "8a90808ab2f71fae57f3dffcbfeeed4cb6c50935bdd322d62eeed54815d8ac87",
    },
    "controls": {
        1: "d7d4af55ed608c5a7263fb15f2b7c0d84ed3c15301b6e190d15ccfff39218925",
        2: "2826d02d68144e257db1c122226bcb7a98553aaab07f7f8f53da8fa753dcec4b",
    },
}


def prepare_scales(root):
    with TemporaryDirectory(dir=root) as tmp:
        _, programs = feedback_walk.prepare_scales(Path(tmp))
        return row_origins.register_cases(root, {"scales": programs})


PANELS = {k: replace(v, clients=CLIENTS) for k, v in trial_table_loop.PANELS.items()}
PANELS["controls"] = replace(row_origins.PANEL, clients=CLIENTS)
PANELS["scales"] = replace(row_origins.PANEL, clients=CLIENTS, registration=SCALES, prepare=prepare_scales)
read = partial(trial_feedback.read, archive="warm-rows", pins=PINS, panels=PANELS)


def cases(key):
    if key == "controls":
        return row_origins.cases()
    if key == "scales":
        return trial_counters.pinned("walk-scales-inputs.json.gz", SCALES)
    return trial_table_loop.cases(key)


def contrasts(rows):
    pairs = {f"{form}/{size}": (f"scales/{form}-independent-{size}", f"scales/{form}-loaded-{size}")
             for form in feedback_walk.FORMS for size in feedback_walk.SCALES}
    return automaton.compare_pairs(rows, pairs)


def score(*, panels=PANELS, reader=read):
    report = trial_record_walk.score(panels=panels, reader=reader)
    report["controls"] = row_origins.score(panel=panels["controls"], reader=partial(reader, "controls"))
    report["scales"] = automaton.evaluate(panels["scales"], partial(reader, "scales"), cases("scales"),
                                          contrasts, check=row_origins.checked)
    return report


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
