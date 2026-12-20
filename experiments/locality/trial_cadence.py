"""Compare one instruction-based row scan detector on all three fixed input sets."""
from dataclasses import replace
from functools import partial

from . import row_origins, trial_automaton, trial_counters, trial_entry as entry, trial_origins
from collect import require

CLIENTS = dict(base=entry.CLIENTS["base"],
               plus="ccd1d265a840e7bc97b127d2fea83e0a5829cf8a9759e799eb74984fbe37d06e")
PANELS = {k: replace(v, clients=CLIENTS) for k, v in trial_origins.PANELS.items()}
PINS = {
    "paired": {
        0: "49576d1d3f684a7e3c238eb6d6d065c00f591660c5e35c0191d79003cfae4775",
        3: "801bcf2957c09561ba03587428e2f32de3f6d2973971aca0c07dd6630c61c372",
    },
    "controls": {
        1: "5561c8b8d3338d1def61c47aff07e7c6f040a51bdb15f3ba2993a807af67e3a5",
        2: "0e9ff13806a5b03cb9957d7a91d7a89219dcd1c4ab75a677342008dc8a37a4a1",
    },
    "transfer": {
        1: "f612da40f5e8af73978a51916ad4369b30ecea10243a33bbbb39de77deefe848",
        2: "bdc99687e3328f2f37c018e4bbf304d990de433c9c11df6e5c2da4c7176a8d74",
    },
}


def read(key, cpu):
    require(key in PANELS and type(cpu) is int and cpu in PANELS[key].cpus, "unregistered cadence archive")
    prefix = "cadence" if key == "paired" else f"cadence-{key}"
    return trial_counters.pinned(f"{prefix}-cpu{cpu}.json.gz", PINS[key][cpu])


def score():
    cohorts = dict(paired=trial_origins, controls=row_origins, transfer=trial_automaton)
    return {key: study.score(panel=PANELS[key], reader=partial(read, key)) for key, study in cohorts.items()}


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
