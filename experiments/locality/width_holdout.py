"""Additional native coin-change runs on six single-threaded Milan boots.

All 17 pairs are new to the locality panel. The three static programs are
already represented. Six of the seven inputs are new. The remaining input
also appears in crossed_byte_store/ct with the two other solvers. The two
low-target rows belonged to an earlier coin_scale calibration. Keep that
split visible, and use no prices from those studies.

The guests ran setarch -R on CPU1. Retain both boots' wait4 series and
exclude every interleaved instrumentation arm. These are standalone CPU
references with no judge deadlines.
"""
from pathlib import Path
import tempfile

from . import default_model as model, inventory_holdout, order_holdout, orders, shape_holdout, size_holdout as size
from .archive_panel import verified
from .order_holdout import comparisons as comparisons
from .size_holdout import Acquisition, ROOT
from .working_set import registered
from collect import require


ARCHIVE = model.HERE / "width-holdout.json.gz"
REFERENCE = "0443d7f501a252cc5dbc93a564cbc324f02b246347c78e8a08f90944f9ea71e8"
PRIOR = "4264f14cc4460b9da1b19dd1a2babdbcdd053eff4c312984ebc7a8e978b23b58"
ENROLLMENT = "080dd1209469cfc6c57f6703efd3486ef58a002ece4c78ccb7661519bb11242d"
SHARED = "839dba557683c0ff7a8dae2accef9f6bfb9ea08865c7ae5478b72d712eace668"
INNER, LATENCY, SCALE = "coin_inner_store", "coin_latency_reuse", "coin_scale"
PANELS = {
    INNER: Acquisition(
        ("n524309-b3", "n524309-b5", "n524309-b11"), 7, "2026-11-28", "graph_stage_cost",
        "2b7e62dc2e42bc12b22b8331a2c45c38de3581b8",
        "897fabe91f9dea722cbe0ca82bc35f04d75b0e92ceb24fa75c38a64197d8c8c4",
        "6b595ac2aeb9b2906923e061e0fe8e8e829adabf48e39ca2fef1f06655e79d92"),
    LATENCY: Acquisition(
        ("new7", "new13"), 5, "2026-11-28", "coin_latency_reuse", "9d77dabb2b72b57bdd65fa64154ab037d13fe177",
        "24d8afb0efb0ac9087ffe7c12b0b9d282ce0c1c3d2cfb7bd857dc167585b191f",
        "8a0eac0e895fecc2ac5bc7e4c8dd7651fae394272453fc2f6111e6eb4b24826e"),
    SCALE: Acquisition(
        ("low", "inside"), 7, "2026-11-28", "graph_stage_cost", "bbebbf4c81d4b47d8bbbed20144155288e8b1dee",
        "ab556b6a5123bf83814fd7751ed42fd57ed27d44bcf4ca0dd15921bd384c7a68",
        "226e16b0c3deb0993dc29bc9dc466077d468ad023fb48cb7d78bbf67d9fe7079"),
}
GENERATORS = {
    INNER: "3c81890dd23e2b11751ee4d29a8f0554552af14d1c22d84810e3c55670c54c37",
    LATENCY: "1957c5aa94f9453bbe3783f337249c6639d53f9fe5621bf663a98283181628a9",
    SCALE: "fc3715b208753be0ea532d7b80bbf4767c6fd1b53d45d4068df73c64d43bdc3b",
}
SOURCES = {s: size.SOURCES[s] for s in ("coin-first", "amount-first", "accumulator")}


def registration(panel):
    spec, path = PANELS[panel], ROOT + panel + "/"
    reg = model.decode_report(registered(path + "registration.json", spec.registration))
    payload = reg["payload"]
    plan = model.decode_report(registered(path + "frozen.json", payload["plan.json"]))
    protocol = plan["protocol"]
    registered(ROOT + "milan/guest.sh", payload["guest.sh"])
    registered(ROOT + spec.guest + "/guest.py", payload["guest.py"])
    require(protocol["modes"]["native"] == [] and protocol["rounds"].count("native") == spec.repetitions
            and len(plan["cases"]) * len(protocol["rounds"]) == reg["expected_rows"]["."],
            "different width schedule")
    if panel == LATENCY:
        registered(ROOT + "graph_stage_cost/guest.py", payload["base_guest.py"])
        registered(ROOT + "coin_reuse/guest.py", payload["reuse_guest.py"])
        require(all(payload[k] == v for k, v in plan["clients"].items()), "different width diagnostics")
    else:
        require(plan["compile_flags"] == orders.FLAGS and plan["client_sha256"] == payload["probe.so"],
                "different width build")
        if panel == SCALE:
            require(plan["source_sha256"]["coin.cpp"] == size.HASHES[SOURCES["coin-first"][0]]
                    and plan["source_sha256"]["prepare.py"] == GENERATORS[SCALE], "different coin solver")
        else:
            require(plan["source_sha256"] == size.HASHES[SOURCES["accumulator"][0]], "different accumulator")
    return reg, plan


def fixtures(panel, plan):
    """Regenerate stdin and the minimum coin count for successive powers of each base."""
    path = ROOT + panel + "/prepare.py"
    p = plan["protocol"]
    functions = size.functions(path, registered(path, GENERATORS[panel]), ("case_data", "encoded", "oracle"))
    if panel == INNER:
        return {f"n{n}-b{b}": functions["case_data"](n, b) for n in p["targets"] for b in p["bases"]}
    if panel == LATENCY:
        return {name: functions["case_data"](**spec) for name, spec in p["inputs"].items()}
    coins = p["denominations"]
    return {name: (functions["encoded"](n, coins), functions["oracle"](n, coins)) for name, n in p["targets"].items()}


def enrollment(sources=None):
    """Decide overlap entirely from earlier registrations, without reading new observations."""
    prior = shape_holdout.enrolled_pairs(sources)
    size_rows, _ = size.enrollment(sources, prior=prior)
    sizes = {(r["binary_sha256"], r["input_sha256"]) for r in size_rows}
    earlier = prior | sizes | inventory_holdout.selected(prior)
    require(len(earlier) == 3361 and model.fingerprint(sorted(earlier)) == PRIOR, "different earlier width pairs")
    old_inputs = {h for _, h in prior}
    previous = {h for _, h in earlier}
    binaries = {b for b, _ in prior}
    require({r["solver"] for r in size_rows if r["input_sha256"] == SHARED and r["panel"] == size.CROSS
             and r["pattern"] == "ct"} == {"coin-first", "amount-first"}, "different shared coin controls")
    for path in {p for p, _ in SOURCES.values()}:
        registered(path, size.HASHES[path])
    rows, registrations, selected = [], {}, set()
    for panel, acq in PANELS.items():
        reg, plan = registrations[panel] = registration(panel)
        data = fixtures(panel, plan)
        for name, case in plan["cases"].items():
            pattern = case["stdin"].removeprefix("inputs/")
            solver = name.removeprefix(pattern + "-") if panel == LATENCY else name.removesuffix("-" + pattern)
            binary, stdin = pair = case["elf_sha256"], case["stdin_sha256"]
            require(reg["payload"]["bin/" + name] == binary and reg["payload"][case["stdin"]] == stdin
                    and solver in plan["protocol"]["solvers"] and solver in SOURCES, "different width payload")
            generated, answer = data[pattern]
            verified(generated, stdin)
            verified(answer, case["expected_sha256"])
            if stdin in old_inputs or pair in earlier or pair in selected:
                continue
            shared = stdin == SHARED
            require(pattern in acq.patterns and binary in binaries and stdin not in size.CUTOFF
                    and (stdin in previous) == shared and (not shared or (panel, solver) == (INNER, "accumulator")),
                    "different width overlap")
            split = None
            if panel == SCALE:
                split, = [s for s in ("training", "holdout") if pattern in plan["protocol"][s]]
            selected.add(pair)
            rows.append(dict(case=f"{panel}/{pattern}/{solver}", panel=panel, language="CPP20", problem="3610093",
                             pattern=pattern, solver=solver, original_case=name, original_split=split,
                             shared_input_with="crossed_byte_store/ct" if shared else None,
                             source_sha256=size.HASHES[SOURCES[solver][0]], generator_sha256=GENERATORS[panel],
                             binary_sha256=binary, input_sha256=stdin, expected_sha256=case["expected_sha256"]))
    require(len(selected) == len(rows) == 17 and model.fingerprint(sorted(selected)) == ENROLLMENT,
            "different width enrollment")
    return rows, registrations


def references(sources=None):
    rows, registrations = enrollment(sources)
    hosts = set()
    for panel, (reg, plan) in registrations.items():
        spec = PANELS[panel]
        cloud = model.decode_report(registered(ROOT + panel + "/evidence/cloud.json", spec.cloud))
        first, second = [size.capacity_journal(panel, reg, plan, boot, cloud[boot], hosts, acquisition=spec)
                         for boot in orders.BOOTS]
        for row in rows:
            if row["panel"] == panel:
                name = row["original_case"]
                row.update(gce_samples_ns=first[name], peer_samples_ns=second[name])
    require(model.fingerprint(rows) == REFERENCE, "different width references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different width holdout")
    cases = {panel: fixtures(panel, registration(panel)[1]) for panel in PANELS}
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                path, defines = SOURCES[row["solver"]]
                source = Path(tmp) / Path(path).name
                source.write_bytes(registered(path, row["source_sha256"]))
                binaries[key] = order_holdout.build(args, source, [*orders.FLAGS, *defines], key)
            data, answer = cases[row["panel"]][row["pattern"]]
            packet = row, binaries[key], verified(data, row["input_sha256"])
            verified(answer, row["expected_sha256"])
            yield (*packet, answer) if with_oracle else packet
