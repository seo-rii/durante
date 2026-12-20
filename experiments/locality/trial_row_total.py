"""Compare the original bare client with the final row changes on one runtime."""
from dataclasses import replace
from functools import partial

from . import (codebook, row_origins, trial_automaton as automaton, trial_counters,
               trial_entry as entry, trial_feedback, trial_rows, trial_warm_rows)
from collect import require

CLIENTS = dict(base=trial_rows.CLIENTS["base"], plus=trial_warm_rows.CLIENTS["plus"])
PANELS = {k: replace(v, clients=CLIENTS) for k, v in trial_warm_rows.PANELS.items()}
PANELS["codebook"] = replace(
    row_origins.PANEL, clients=CLIENTS,
    registration="f76591d318555ce98f651138616cfe187378d9eb18f41ab8d59372ed848273ab",
    prepare=partial(trial_feedback.prepare, group="codebook", study=codebook))
PINS = {
    "paired": {
        0: "745eed6e162689dbbaa1f3eb1a9db1ec835b51c7fb480734d546f210c030e4c3",
        3: "1db31e7d108919783ec4578281cf9c508d46a6a165b449d28f82fc2dc0291c76",
    },
    "transducer": {
        1: "ccfa6de80030cdc50c84cd614039aa8b54e433d4c16404498ca4168754419d94",
        2: "c5dcf400d7443a7004b15c048ad4884e1caa9e6fb4c0744965a1d6e682a9ab6f",
    },
    "walk": {
        1: "cd6c348ca675ea6c82326e7614f121f49bb6ac893ac80d108ecf6be456c7cc39",
        2: "b0bbbe0469d5a3a7c6719a17bcd2d29ebd2c03869f99e58347685a2f7cf3e79a",
    },
    "roads": {
        1: "00b4643fab248d7ea9d34592e2cfba6962900dc501807660025f013769e55147",
        2: "222032f307585a3a4f6ecb497c38ab999024da34da5efd7bea96255731ce293c",
    },
    "transfer": {
        1: "4cbf6081b748ecef49024a05f639344d18b0d6ace1cdb3987531933c7870e085",
        2: "dafa731c66d2f5f509cdd333d20048d883c3075f50015bc20585d4147613ab8c",
    },
    "scales": {
        1: "5af27dfd5f953047ee916c722a8bf3761b7d816d7a57d1f5b0e12c0cd271411f",
        2: "9a4e9fd9cea63fa475f23b479cb4b03677211fa137ab5c04feff27e3fece1218",
    },
    "controls": {
        1: "530086f283ce86bf0ede275502c0083449014340ab0a98bd8c021e3ef892e3f0",
        2: "cef66c986e0eb83f95804f190948d1fff3109802c51db7b3f9e71d98285a24de",
    },
    "codebook": {
        1: "c346958d42dff670879bcd05b9c55ad8de322e363af67f4bddfa69bb59c795f8",
        2: "b63cc8197e3ae8fdaa3e7373b90408d6dad9d14e10e80014e9c0c0250b6cf7fd",
    },
}
read = partial(trial_feedback.read, archive="row-total", pins=PINS, panels=PANELS)
RECHECK = replace(PANELS["codebook"], cpus=(5, 6))
RECHECK_PINS = {
    5: "f327a25bd066ae4844439f9973444d3530c88c07541f1bc1168de131d7ea465c",
    6: "543b4728d0f296b95c209cd92de0a58eb32572b49410c9c2ed0d6b8863eadd42",
}


def cases(key):
    if key == "codebook":
        return trial_counters.pinned("codebook-inputs.json.gz", PANELS[key].registration)
    return trial_warm_rows.cases(key)


def recheck(cpu):
    """Keep the later decoder runs outside the original pair and its score."""
    require(type(cpu) is int and cpu in RECHECK.cpus, "unexpected decoder recheck CPU")
    archive = trial_counters.pinned(f"second-pair-codebook-cpu{cpu}.json.gz", RECHECK_PINS[cpu])
    return entry.checked(archive, cpu, cases("codebook"), entry.model.read_model(), RECHECK)


def contrasts(rows, *, name="codebook", study=codebook):
    inputs = {f"{build}/{b}": tuple(f"{name}/{build}/{b}/{order}" for order in study.ORDERS)
              for build in study.BUILDS for b in study.SIZES}
    methods = {f"{compiler}/{b}/{order}": tuple(f"{name}/{compiler}-{method}/{b}/{order}"
                                                 for method in study.METHODS)
               for compiler in ("gcc", "rust") for b, order in study.SAMPLES}
    return dict(automaton.compare_pairs(rows, inputs), methods=automaton.compare_pairs(rows, methods))


def score(*, panels=PANELS, reader=read):
    report = trial_warm_rows.score(panels=panels, reader=reader)
    report["codebook"] = automaton.evaluate(
        panels["codebook"], partial(reader, "codebook"), cases("codebook"), contrasts)
    return report


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
