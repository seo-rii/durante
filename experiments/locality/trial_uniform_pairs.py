"""Run one installed and one experimental library on both sets of worker inputs."""
from dataclasses import replace

from . import (default_model as model, trial_change_panel as changes, trial_entry as entry,
               trial_feedback, trial_saved_update as historical, trial_terminal_pairs as recent)
from collect import require


CLIENTS = dict(base=model.R1_CLIENT, plus=recent.CLIENTS["plus"])
HISTORY = tuple(historical.PANELS)
READY = tuple(recent.PANELS)
PANELS = {key: replace(panel, clients=CLIENTS, cpus=(4, 6))
          for source in (historical, recent) for key, panel in source.PANELS.items()}
PINS = {
    "paired": {
        4: "122d2746d94e7db4e718a5bb9a6b961d3a51ad8bf12bc08af6d2d2231957ab22",
        6: "a894a6a1904124caaa3e1d5b89b9b65a8ca26859070c17fcb4f7a8c1fed4dcea",
    },
    "branches": {
        4: "1cc548e4dbbc032c95527c1d4374176b67bdc22d8e3f61f38a4474b171ced186",
        6: "82b3c807a49ab2f4a90b207fd1ddd8d950b877dba310be98017397e850889409",
    },
    "xornearest": {
        4: "6651c837ed4b29adc1b0b42a84ff1f33fd84e378fca8f2f28633ae62d94d505b",
        6: "f2af00f5082a0d8f8a7720459c671712f0aed90b8ec359259b88a901f1ec559c",
    },
    "changes": {
        4: "41362609088352c9092c28bed81d84f7e2999a1cb68904554d3be1ded6862f15",
        6: "b5e5c22bb1a47e0e8dc09c239df1883caa24fcceb0ff3520c24b16f495248ab1",
    },
    "updates": {
        4: "8860e43de388532bc1b6d1112cb04f1985bee8541be7fe187158dcd446dbba86",
        6: "f6274af3df9a930ca8570041c853d43f2ec34ec691ca3d8cbe8b72fcef1acdc9",
    },
    "keyslots": {
        4: "fd2c00a9edda2432143d5543de953fe220fa12c3843fc4491a16df4b99c31c6b",
        6: "81e9eda6872f75fc1c1c2c63a06d27be8d770570d33af1efc792f7fecfb1bd7a",
    },
    "operands": {
        4: "16fff13eefd63d1790ae92af4cd4df177ad3ee78bfc7fc5476e05e1bf855b172",
        6: "b4eade9b4bddb17c3cad6911f42c7c8c9a44def3a5bd4c19f70b88bf38e224fa",
    },
    "compute": {
        4: "430ece1dc335a61ed84496ec29a5236bf7d0f11063c0bf2ad616b429474a5080",
        6: "dc1f7805044e48b617e9f9a308bb81adfb0304837a5915c57916d96031039137",
    },
    "reuse": {
        4: "597976d57eecfff0db2773d2f4c43f5dca81b81d8c40b9c45aff022917ba90d1",
        6: "ef19de90102e87cfad75d76fa0e6a3d93e453f9f30f3ddd51201699aa8db356e",
    },
    "links-grid": {
        4: "28648c5aeac63186cea9e9c5914befbe31df6058703904af5fbdad4fca462519",
        6: "03cd0974a8a80f3c711504dc6075f1288e4abd18d779ae68fa0f2ddfc7545cf7",
    },
    "routing-sum": {
        4: "b1b844c53e97e51925122dae7baab1362095c31ed8d61a0b5b346f1c9ffee662",
        6: "c4c9c1ce17535da00e8849b953922fc8e6f0149f98fbc1944ea4918dbf6ccdf2",
    },
    "owner-span": {
        4: "ab7e2ba2794cd79b2f24433797e9bbccdcc5187a1ed000b6badfee7db4560fb6",
        6: "fa0a5382f10ea061a859f9c1846ed176806d5bba49bcfc683da35b8793b035a7",
    },
    "ids-steps": {
        4: "50ad72e4044fc5d77ea8f2b10b5eb54e51cf422fcd34173038181a07facad8f9",
        6: "40e6bd426ef725a5305683e0876c8ec365e9ea4c427fc45e5a422e5478230f64",
    },
    "join-pairs": {
        4: "004de0c5e33e04f4a07223c988ffbacd6497d762e77dc1afe366a15ee7f16048",
        6: "b14b5734590fd5258e08b0e1dabeddea974e94709cbc7226a0889dfa3c1330fd",
    },
    "price-flow": {
        4: "174a0c62b654a9cd790a73d0dce26cb5ad7c066e9d55f09c720d4997df88e306",
        6: "e977546c9ccef9f33acf417ef658614c48f7c68298ea07c3da9228882bb44dca",
    },
}


def read(key, cpu):
    require(key in PINS, "unregistered common client recording")
    return trial_feedback.read(key, cpu, archive="uniform-clients", pins=PINS, panels=PANELS)


def cases(key):
    require(key in PANELS, "unregistered common client schedule")
    return (historical if key in HISTORY else recent).cases(key)


def registrations():
    """Check disjoint coverage without combining verdicts from different servers."""
    require(tuple(PANELS) == HISTORY + READY and CLIENTS == dict(base=model.R1_CLIENT, plus=recent.CLIENTS["plus"]),
            "different common client selection")
    return verify(PANELS, CLIENTS, historical.PANELS, recent.PANELS, cases)


def verify(panels, clients, history, ready, read_cases):
    """Verify one fixed client pair against both original schedules and registrations."""
    require(tuple(panels) == (*history, *ready), "different common worker schedules")
    batches, totals = [], {}
    for label, source in (("history", history), ("ready", ready)):
        specs = []
        launches = 0
        for key, original in source.items():
            panel = panels[key]
            rows = read_cases(key)
            require(panel == replace(original, clients=clients, cpus=(4, 6))
                    and model.fingerprint(rows) == panel.registration, "different common client schedule")
            launches += 2 * (4 + 2 * panel.native_each_side) * len(rows)
            specs.extend(rows)
        require(len({row["name"] for row in specs}) == len(specs), "repeated common client case")
        batches.append(specs)
        totals[label] = dict(cases=len(specs), problems=len({r["name"].split("/", 1)[0] for r in specs}),
                             binaries=len({r["binary"] for r in specs}), launches=launches)
    changes.distinct(batches[1], batches[0])
    problems = [{r["name"].split("/", 1)[0] for r in batch} for batch in batches]
    require(problems[0].isdisjoint(problems[1]), "overlapping worker problems")
    return dict(clients=clients, schedules=tuple(panels), cpus=(4, 6), **totals)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], registrations, cohorts=PANELS)
