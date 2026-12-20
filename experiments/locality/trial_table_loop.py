"""Measure in-place row updates and paired arrays on the previous five cohorts."""
from dataclasses import replace
from functools import partial

from . import trial_entry as entry, trial_feedback, trial_record_walk

CLIENTS = dict(base=trial_record_walk.CLIENTS["plus"],
               plus="577367ce1b62212dd306b3ec3b09025bdaaae87699598c10f1716a55954a4a51")
PANELS = {k: replace(v, clients=CLIENTS) for k, v in trial_record_walk.PANELS.items()}
PINS = {
    "paired": {
        0: "ead242d0b983d3ea5cf8dd8df1f62f17d17555ba34edfa963917a7c2070b250f",
        3: "9a5659971c1963db46dc79c3e61e4bcf663cbed7ed2cf5d6338ad87f3b548479",
    },
    "transducer": {
        1: "b3fa94410aea1e46ac526f82fdd2b1a76b4a6d465e8a5598b38518b25df0b517",
        2: "6075fe6365b651ec29b08a2dd94a0f4b8a97dd051b55ba570c1c2d8c0421a3e0",
    },
    "walk": {
        1: "8f0909d39edf284b50745198df6e2e6f2577661c7a42bf67e327c8a8574ff525",
        2: "643d2b1afe2d122e8fa9c40c7c8871965ff71a91beeca9c0fd43ca9d7a5d96fe",
    },
    "roads": {
        1: "ccfd5d3da086db167099137dd00375ed0e6be34e80b1f83174c936e71ef6187c",
        2: "fec10d1763bf5f312b6cfe37229d83f0f15946280f2f220076ac551502310649",
    },
    "transfer": {
        1: "8513cdc68029d5014b453e2956fbc6da0f8d672b47ef4f3306bbf78e2f5f1194",
        2: "71f66f1baa1e43caac668c4c273b102851b2747bcd9a1c598be0131eec661065",
    },
}
cases = trial_record_walk.cases
read = partial(trial_feedback.read, archive="table-loop", pins=PINS, panels=PANELS)
score = partial(trial_record_walk.score, panels=PANELS, reader=read)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
