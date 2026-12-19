"""Native reference times for combinations omitted from the earlier transfers.

Recover the 3000 ms reference-solver calls that set historical limits,
and the unused executable/input pairs from standalone capacity tests.
Neither source provides new timeout votes or contributes training data.
"""
import base64
from pathlib import Path
import tempfile
from types import SimpleNamespace

from . import cutoff_replay, default_model as model, envelope_holdout as envelope, nonzero_reference
from . import order_holdout, orders, paired_limits, recombined_limits, revision, size_holdout as size
from . import snapshot_reference, snapshot_replay, width_holdout as width
from .archive_panel import digest, verified
from collect import require


PRIOR = "2d029599a5ee6cad6efd796137a3412b4f8ab8c463c74f47e6986ec3479bfe61"
STANDALONE = "fd32d1edbc361c55c73c517838fc43e058147719214582aa7bfd401dbf6dda18"
PAIRS = "4774a471178936bc18f54dd666ca086af169cd714d522d593336ee940e7ee734"
REFERENCE = "b5e771a0ce863ae2f8dc67240279b20410d4e891a42133d864530d90c73a4c8f"
REUSE = "coin_reuse"
COIN = size.Acquisition(
    ("dense", "sparse"), 5, "2026-11-28", REUSE, "ecebbedf93cdb02a44c099fd181d4ee770dd0dd0",
    "143c6856da8bb9ac6876e5de10dd1feb038e3ace7eb52c5271c48577a8005df7",
    "a95bac0191d86697289a50498c1ae2abe863018a3896f9f2c7d0b090a616c77f")


def prior_pairs(sources):
    prior = recombined_limits.prior_pairs(sources)
    direct = revision.read(cutoff_replay.archives(recombined_limits)[0])["reference"]
    extra = snapshot_reference.checked(revision.read(snapshot_replay.ARCHIVE)["reference"])
    prior.update((r["binary_sha256"], r["input_sha256"]) for r in direct + extra + nonzero_reference.references())
    require(len(prior) == 3412 and model.fingerprint(sorted(prior)) == PRIOR, "different earlier timing pairs")
    return prior


def coin_plan():
    path = size.ROOT + REUSE + "/"
    reg = model.decode_report(size.registered(path + "registration.json", COIN.registration))
    payload = reg["payload"]
    plan = model.decode_report(size.registered(path + "frozen.json", payload["plan.json"]))
    size.registered(size.ROOT + "milan/guest.sh", payload["guest.sh"])
    size.registered(size.ROOT + "graph_stage_cost/guest.py", payload["base_guest.py"])
    size.registered(path + "guest.py", payload["guest.py"])
    protocol = plan["protocol"]
    require(protocol["modes"]["native"] == [] and protocol["rounds"].count("native") == COIN.repetitions
            and all(payload[k] == v for k, v in plan["clients"].items()), "different coin control")
    return reg, plan


def select(plans, prior):
    """Choose by SHA pair only. Keep the first registration of a duplicate."""
    selected = {}
    binaries, inputs = map(set, zip(*prior))
    for panel, (reg, plan) in plans.items():
        for name, case in plan["cases"].items():
            pair = case["elf_sha256"], case["stdin_sha256"]
            payload = reg["payload"]
            require(payload["bin/" + name] == pair[0] and payload[case["stdin"]] == pair[1],
                    "changed capacity payload")
            if pair in prior or pair in selected:
                continue
            require(pair[0] in binaries and pair[1] in inputs, "unknown executable or input")
            pattern = case["stdin"].removeprefix("inputs/")
            solver = name.removesuffix("-" + pattern) if panel == width.INNER else name.removeprefix(pattern + "-")
            selected[pair] = (panel, name, solver, case["expected_sha256"])
    return selected


def checked(rows):
    require(type(rows) is list and model.fingerprint(rows) == REFERENCE, "changed anchor references")
    return rows


def registration(sources, libdir=None):
    prior = prior_pairs(sources)
    # Prefer the seven-run inner-store study over the five-run reuse study.
    plans = {size.NARROW: size.capacity_registration(size.NARROW), size.CROSS: size.capacity_registration(size.CROSS),
             width.INNER: width.registration(width.INNER), REUSE: coin_plan()}
    selected = select(plans, prior)
    require(len(selected) == 21 and model.fingerprint(sorted(selected)) == STANDALONE, "changed standalone set")
    panels = {panel: envelope.metadata(sources, panel) for panel in envelope.PINS}
    anchors, inputs = {}, {}
    for panel, (_, plan, _) in panels.items():
        for problem, info in plan["protocol"]["problems"].items():
            solver = info["solvers"][0]
            for n in plan["protocol"]["sizes"]:
                item = plan["inputs"][problem][str(n)]
                stdin, expected = item["stdin"], item["expected_stdout"]
                pair = plan["binaries"][solver], digest(stdin.encode())
                require(inputs.setdefault(pair[1], (stdin, expected)) == (stdin, expected),
                        "different answer for anchor input")
                # Base 17 appeared twice. Keep the first registration as in the original holdout.
                if pair in anchors:
                    require(panel == envelope.MIDPOINTS and problem == "base17-coins", "duplicate native anchor")
                    continue
                anchors[pair] = panel, (problem, n, solver)
    pairs = sorted(anchors.keys() | selected.keys())
    require(len(anchors) == 15 and len(pairs) == 27 and not prior.intersection(pairs)
            and model.fingerprint(pairs) == PAIRS, "changed anchor enrollment")

    # No native times enter the selection.
    seen, native, standalone = set(), {}, {}
    for panel, (reg, plan, hosts) in panels.items():
        native[panel] = [envelope.journal(sources, panel, reg, plan, boot, hosts[boot], seen, anchors=True)
                         for boot in orders.BOOTS]
    hosts_seen = set()
    for panel, (reg, plan) in plans.items():
        acq = {**size.CAPACITY, width.INNER: width.PANELS[width.INNER], REUSE: COIN}[panel]
        cloud = model.decode_report(size.registered(size.ROOT + panel + "/evidence/cloud.json", acq.cloud))
        standalone[panel] = [size.capacity_journal(panel, reg, plan, boot, cloud[boot], hosts_seen, acquisition=acq)
                             for boot in orders.BOOTS]
    require(all(("boot_sha256", boot) not in hosts_seen for boot in seen), "shared host across timing boundaries")
    source = size.build_sources(sources)
    binaries = {}
    with tempfile.TemporaryDirectory() as tmp:
        for pair in pairs:
            binary, key = pair
            stdin, answer = inputs[key]
            solver = selected[pair][2] if pair in selected else anchors[pair][1][2]
            path, flags = size.SOURCES[solver]
            if binary not in binaries:
                src = Path(tmp) / Path(path).name
                src.write_bytes(source[path])
                binaries[binary] = order_holdout.build(SimpleNamespace(libdir=libdir), src, [*orders.FLAGS, *flags],
                                                        binary)
            row = dict(case=f"{solver}/{key[:12]}", language="CPP20", solver=solver, binary_sha256=binary,
                       input_sha256=key, expected_sha256=digest(answer.encode()))
            if pair in selected:
                panel, name, _, expected = selected[pair]
                require(expected == row["expected_sha256"], "different standalone oracle")
                row.update(standalone_panel=panel, standalone_case=name,
                           wait4_ns=[boot[name] for boot in standalone[panel]])
            if pair in anchors:
                panel, cell = anchors[pair]
                require(cell[2] == solver, "different anchor solver")
                spec = dict(problem=cell[0], stdin=stdin, expected_stdout=answer)
                artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binaries[binary]).decode())
                request = paired_limits.request_sha(spec, artifact, paired_limits.AMPLE)
                groups = [boot[cell][paired_limits.AMPLE] for boot in native[panel]]
                require(all(g["request_sha256"] == request and len(g["trials"]) == 8 for g in groups),
                        "different reference request or count")
                row.update(worker_panel=panel, request_sha256=request,
                           worker_ns=[[t["cpu_ns"] for t in g["trials"]] for g in groups])
            yield row, binaries[binary], stdin.encode(), answer.encode()
