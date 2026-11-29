"""Replay the archived C++ and Rust count comparisons for the four Java timing builds."""
from collections import Counter
from itertools import product
import json
from operator import itemgetter
from pathlib import Path

STUDY = Path(__file__).resolve().parent
ARMS = ("main", "runtime", "client", "both")
LANGUAGES = ("cpp-static", "cpp-dyn", "rust")
MODES = ("durante", "budget-large", "latency", "budget-half")
COUNTERS = ("instructions", "rep_bytes", "rep_entries")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_cells(arm, cells, expected_cells):
    require(set(cells) == expected_cells, f"{arm}: missing or extra contest cells")
    for cell, row in cells.items():
        complete = not cell.endswith("/budget-half")
        require(row["errors"] == [] and row["valid"] is complete and row["complete"] is complete,
                f"{arm}/{cell}: unexpected measurement state")
        for counter in COUNTERS:
            value = row[counter]
            if complete:
                require(type(value) is int and 0 <= value < 2**64, f"{arm}/{cell}: invalid {counter}")
            else:
                require(value is None, f"{arm}/{cell}: stopped measurement has a complete counter")


def verify(evidence, timing):
    provenance = timing["provenance"]
    require(evidence["schema"] == 1 and evidence["langs"] == list(LANGUAGES),
            "unexpected count panel or languages")
    require(set(evidence["configs"]) == set(evidence["cells"]) == set(provenance["configs"]) == set(ARMS),
            "incomplete configuration matrix")
    for arm in ARMS:
        expected = {key: provenance["configs"][arm][key] for key in ("client_sha256", "libdynamorio_release_sha256")}
        require(evidence["configs"][arm] == expected, f"{arm}: runtime/client identity mismatch")

    problems = provenance["input_sha256"]
    expected_cells = {"/".join(parts) for parts in product(problems, LANGUAGES, MODES)}
    require(len(problems) == 7, "incomplete contest problem panel")
    for arm, cells in evidence["cells"].items():
        validate_cells(arm, cells, expected_cells)

    compared = Counter()
    stopped = 0
    differences = []
    for cell, base in evidence["cells"]["main"].items():
        _, lang, mode = cell.split("/")
        for arm in ARMS[1:]:
            other = evidence["cells"][arm][cell]
            if mode == "budget-half":
                stopped += 1
                continue
            compared[lang] += 1
            if any(other[k] != base[k] for k in COUNTERS):
                require(lang == "rust", f"{arm}/{cell}: C++ counters differ")
                differences.append({"cell": cell, "config": arm, "base": base, "other": other})

    require(evidence["compared"] == sum(compared.values()) and evidence["differences"] == [],
            "published comparison totals disagree with cells")
    ordered = itemgetter("cell", "config")
    require(sorted(differences, key=ordered) == sorted(evidence["maps_dependent_differences"], key=ordered),
            "published Rust differences disagree with cells")
    instruction_deltas = [r["other"]["instructions"] - r["base"]["instructions"] for r in differences
                          if r["other"]["instructions"] != r["base"]["instructions"]]
    return {"completed_comparisons": dict(compared), "stopped_state_comparisons": stopped,
            "rust_instruction_delta_range": [min(instruction_deltas), max(instruction_deltas)] if instruction_deltas else [],
            "rust_differences": {key: sum(row["base"][key] != row["other"][key] for row in differences)
                                 for key in COUNTERS}}


if __name__ == "__main__":
    evidence = json.loads((STUDY / "evidence/count-parity.json").read_bytes())
    timing = json.loads((STUDY / "results.json").read_bytes())
    print(json.dumps(verify(evidence, timing), indent=2))
