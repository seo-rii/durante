"""Evaluate the frozen clients on nearest XOR, outside every earlier comparison."""
from dataclasses import replace
from functools import partial

from . import (default_model as model, row_origins, trial_automaton, trial_branch_worker,
               trial_client_comparison as comparison, trial_counters, trial_entry as entry,
               trial_feedback, trial_row_total, trial_rows, trial_run, trial_v15r1,
               worker_clock, xornearest)
from collect import require


CLIENTS = dict(base=trial_rows.CLIENTS["base"], plus=trial_run.BACKPORT_LOOP_ROWS)
PANEL = replace(row_origins.PANEL, clients=CLIENTS,
                registration="9bd850eea43eebbd363e590055df4992f5b440f2814b69c2c9bf3dfdf6823878",
                prepare=partial(trial_feedback.prepare, group="xornearest", study=xornearest))
PANELS = {"xornearest": PANEL}
PINS = {
    1: "51d9f1ac07eed4e95b3fa3437f48aba840b298134f3d2c49ea14106779ca49c2",
    2: "31ab3470b7c4d12a247ab8bf3b122847fe8e5d9b0029d6c3bee9a303e851cc53",
}


def cases(key):
    require(key in PANELS, "unregistered nearest XOR group")
    items = [dict(name=r["case"], binary=r["binary_sha256"], stdin=r["input_sha256"],
                  stdout=r["expected_sha256"]) for r in trial_v15r1.packets(key)]
    items.sort(key=lambda r: r["name"])
    require(model.fingerprint(items) == PANEL.registration, "different nearest XOR cases")
    return items


def read(key, cpu):
    require(key in PANELS and type(cpu) is int and cpu in PANEL.cpus, "unexpected nearest XOR capture")
    return trial_counters.pinned(f"xor-endpoints-cpu{cpu}.json.gz", PINS[cpu])


def score():
    specs = cases("xornearest")
    reader = partial(read, "xornearest")
    group, cost = trial_branch_worker.paired(trial_v15r1.XOR)
    selected, *values = comparison.collect({"xornearest": group}, PANEL, specs, reader, model.read_model())
    direct = trial_automaton.evaluate(PANEL, reader, specs, partial(
        trial_row_total.contrasts, name="xornearest", study=xornearest))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=CLIENTS,
                server=trial_v15r1.SERVER, installed=model.R1_CLIENT, cost=cost, clock=worker_clock.WORKER._asdict(),
                model_sha256=model.FROZEN_SHA256, direct=direct, worker_cpus=comparison.WORKER_CPUS,
                diagnostic_cpus=PANEL.cpus, native_launches=sum(
                    len(v) for cell in group["cells"].values() for v in cell.values()),
                matched=comparison.summarize(selected["xornearest"], *values))


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, score)
