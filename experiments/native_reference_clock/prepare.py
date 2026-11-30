"""Freeze native workloads, controls, execution order and incumbent model predictions."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.coin_solver_clock.estimate_input import measure
from experiments.coin_solver_clock.model import load_model
from experiments.frontier_short_clock.prepare import encoded
from experiments.native_reference_clock.corpus import cases, reference_stdout
from experiments.operand_checkpoint_cost.prepare import write_payload
from experiments.residue_fallback_clock.model import reprice

BASE = "22d2195c1ba7e66a9c53ee649fa4b84a0a58f4e5"
PHASES = ("primary", "repeat", "cross")


def orders(cells):
    keys = sorted((c["case"], c["solver"]) for c in cells)
    if len(keys) != len(set(keys)) or len(keys) != 20:
        raise ValueError("expected twenty distinct solver/input pairs")
    result = {}
    for phase, stride, initial in zip(PHASES, (1, 19, 7), (0, 19, 5)):
        launches = [["reference", "reference", i, "native", "anchor"] for i in range(9)]
        group = 0
        for rep in range(7):
            for i in range(len(keys)):
                case, solver = keys[(initial + rep * 3 + i * stride) % len(keys)]
                launches.extend([["reference", "reference", group, "native", "before"],
                                 [case, solver, rep, "native", "solution"],
                                 ["reference", "reference", group, "native", "after"]])
                group += 1
        result[phase] = launches
    return result


def prepare(binary_dir, runtime, archive):
    parent = HERE.parent / "connectivity_latency"
    source = {"guest.py": HERE / "guest.py", "prior_guest.py": parent / "guest.py",
              "reader.py": HERE.parents[1] / "collect.py", "model.py": parent / "model.py", "study.py": parent / "study.py"}
    files = {k: p.read_bytes() for k, p in source.items()}
    cells = cases()
    expected = {"reference": sha256(reference_stdout().encode()).hexdigest()}
    files["inputs/reference"] = b""
    for name in {c["solver"] for c in cells} | {"reference"}:
        files["bin/" + name] = (binary_dir / name).read_bytes()
    model = load_model()
    targets = []
    for cell in cells:
        name, solver = cell["case"], cell["solver"]
        data = cell["stdin"].encode()
        gold = sha256(cell["expected_stdout"].encode()).hexdigest()
        if gold != cell["stdout_sha256"] or sha256(data).hexdigest() != cell["input_sha256"]:
            raise ValueError("inconsistent oracle bytes")
        if expected.setdefault(name, gold) != gold or files.setdefault("inputs/" + name, data) != data:
            raise ValueError("different shared input or answer")
        pred, ins, outs = measure(model, binary_dir / solver, runtime, BytesIO(data))
        cpu = pred["forecast_ns"]
        if pred["solver"] == "residue":
            cpu = reprice(pred)["forecast_ns"]
        if pred["solver"] is None:
            if solver in ("residue","frontier","bundles") or ins is not None or outs is not None:
                raise ValueError("lost a supposedly registered solver")
        elif (ins,outs) != (cell["input_sha256"],gold):
            raise ValueError("wrong incumbent measured answer")
        targets.append({k:v for k,v in cell.items() if k not in ("stdin","expected_stdout")} |
                       dict(incumbent_ns=cpu, incumbent_state=pred["state"], executable_sha256=pred["executable_sha256"]))
    panel = dict(cases=targets, orders=orders(targets), expected=expected)
    files["panel.json"] = encoded(panel)
    write_payload(files, archive)
    return dict(**panel, reference_commit=BASE, archive_sha256=sha256(archive.read_bytes()).hexdigest(),
                files=[{"file":k,"sha256":sha256(v).hexdigest()} for k,v in sorted(files.items())])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("binary_dir", "runtime", "archive", "registration"):
        p.add_argument(key,type=Path)
    args=p.parse_args()
    args.registration.write_bytes(encoded(prepare(args.binary_dir,args.runtime,args.archive)))
