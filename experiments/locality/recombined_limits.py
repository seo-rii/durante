"""Replay the remaining native requests in four Milan worker grids.

The original worker holdout reserved the highest deadline for a CPU label
and required at least 2x headroom on both inputs. Take the entire unused
part of those grids, excluding the separate 17 ms coin control. Every ELF
and every stdin was seen before, but never in these combinations. All
four limits are verdicts only, including the highest. No completion times
from these requests enter calibration or timing accuracy statistics.
"""
from pathlib import Path
import tempfile

from . import cutoff_holdout as cutoff, deadline_holdout as deadline, default_model as model
from . import envelope_holdout, inventory_holdout, limit_stability, margin_holdout as margin
from . import order_holdout, orders, shape_holdout, size_holdout, width_holdout, worker_holdout as worker
from .archive_panel import digest, verified
from collect import require, uint


PANEL = "recombined-limits"
PANELS = (worker.EDIT, worker.VERDICTS, worker.CALLER, worker.EARLY)
PRIOR = "47037519adaa90671020d817d7d4656fc15fb356a90d6bb3a782126bd6e68904"
REFERENCE = "27cb14c2610ac1eb183b13c07619e9e8dc7ea9f978483210036dcee0e4e77b03"
SOURCES = {
    "full16": cutoff.SOURCES["full16"],
    "s16a32": envelope_holdout.SOURCES["small-s16a32"],
    "checked-both": cutoff.SOURCES["checked-both"],
    "amount-first": margin.SOURCES["amount-first"],
}


def prior_pairs(sources):
    """Reconstruct prior enrollment without opening the new measurement archives."""
    prior = shape_holdout.enrolled_pairs(sources)
    sizes, _ = size_holdout.enrollment(sources, prior=prior)
    earlier = prior | inventory_holdout.selected(prior) | {(r["binary_sha256"], r["input_sha256"]) for r in sizes}
    require(model.fingerprint(sorted(earlier)) == width_holdout.PRIOR, "different earlier width pairs")
    previous = {h for _, h in prior}
    width = set()
    for panel in width_holdout.PANELS:
        _, plan = width_holdout.registration(panel)
        for item in plan["cases"].values():
            pair = item["elf_sha256"], item["stdin_sha256"]
            if pair[1] not in previous and pair not in earlier:
                width.add(pair)
    require(model.fingerprint(sorted(width)) == width_holdout.ENROLLMENT, "different width enrollment")
    _, plan, _ = cutoff.metadata(sources)
    pairs = earlier | width
    for _, item in cutoff.fixtures(sources, plan):
        pairs.update((sha, digest(item["stdin"].encode())) for sha in plan["binaries"].values())
    require(len(pairs) == 3392 and model.fingerprint(sorted(pairs)) == PRIOR, "different recombination history")
    return pairs


def schedule(plan, boot):
    protocol = plan["protocol"]
    if "target" not in protocol:
        yield from cutoff.schedule(plan, boot)
        return
    # Both coin guests repeated the same order, reversing only on boot two.
    grid = [(name, solver, ms) for name, item in plan["inputs"].items()
            for solver in protocol["solvers"] for ms in item["grid_ms"]]
    target = [(protocol["target"], protocol["target_solver"], ms) for ms in protocol["target_ms"]]
    for rep in range(protocol["target_repeats"]):
        cells = grid + target if rep < protocol["grid_repeats"] else target
        for cell in cells[::-1] if boot == "repeat" else cells:
            yield [rep, *cell]


def grid(docs, prior):
    """Decide the complement of the worker grid before reading any receipts."""
    plan = docs["plan.json"]
    binaries, inputs = map(set, zip(*prior))
    covered = {(name, solver) for name, solver, *_ in worker.grid(docs)}
    for name, item in plan["inputs"].items():
        if name == plan["protocol"].get("target"):
            continue
        stdin = digest(item["stdin"].encode())
        for solver, binary in plan["binaries"].items():
            pair = binary, stdin
            if (name, solver) in covered:
                require(pair in prior, "missing earlier worker pair")
                continue
            require(pair not in prior and binary in binaries and stdin in inputs and solver in SOURCES,
                    "different recombined pair")
            yield name, solver, item, pair


def attach(sources, panel, docs, cells, seen):
    for boot in deadline.BOOTS:
        records = worker.journal(sources, panel, docs, boot, seen)
        for (index, slot, response, request), expected in zip(records, schedule(docs["plan.json"], boot), strict=True):
            rep, name, solver, ms = slot
            require(list(slot) == expected and uint(rep, "rep") == expected[0] and uint(ms, "ms") == expected[3],
                    "different recombined schedule")
            if (name, solver, ms) not in cells:
                continue
            row, cell = cells[name, solver, ms]
            if not cell["trials"]:
                cell["request_sha256"] = request["request_sha256"]
            require(cell["request_sha256"] == request["request_sha256"], "changed native request")
            vote = deadline.receipt(response, request["stdout"], row, ms, ample=False)
            cell["trials"].append(dict(vote, boot=boot, rep=rep, index=index, native_sha256=model.fingerprint(request)))
    order = [(b, r) for b in deadline.BOOTS for r in range(3)]
    require(all([(t["boot"], t["rep"]) for t in cell["trials"]] == order for _, cell in cells.values()),
            "missing or repeated native vote")


def references(sources=None):
    require(sources is not None, "supply the pinned Aonohako sources")
    prior = prior_pairs(sources)
    hashes = {solver: digest(margin.source(sources, path)) for solver, (path, _) in SOURCES.items()}
    rows, seen = [], set()
    for panel in PANELS:
        docs = worker.metadata(sources, panel)
        problem = docs["plan.json"]["protocol"].get("problem_id", "edit-live")
        cells = {}
        for name, solver, item, (binary, stdin) in grid(docs, prior):
            case = f"{panel}/{name}/{solver}"
            oracle = item["expected_stdout"]
            sha = digest(oracle.encode())
            limits = [deadline.cell(case, str(ms), ms, None) for ms in item["limits_ms"]]
            row = dict(case=case, panel=panel, problem=problem, solver=solver, language="CPP20",
                       binary_sha256=binary, source_sha256=hashes[solver], input_sha256=stdin, stdin=item["stdin"],
                       oracle=oracle, oracle_sha256=sha, output=oracle, expected_sha256=sha, limits=limits)
            rows.append(row)
            for cell in limits:
                cells[name, solver, cell["limit_ms"]] = row, cell
        attach(sources, panel, docs, cells, seen)
    limit_stability.check_registrations(rows, 10, 40)
    require(model.fingerprint(rows) == REFERENCE, "different recombined references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different recombined holdout")
    require(args.sources is not None, "supply the pinned Aonohako sources")
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                path, defines = SOURCES[row["solver"]]
                src = Path(tmp) / Path(path).name
                src.write_bytes(verified(margin.source(args.sources, path), row["source_sha256"]))
                binaries[key] = order_holdout.build(args, src, [*orders.FLAGS, *defines], key)
            elf = binaries[key]
            require(all(margin.request_sha(row, elf, c["limit_ms"]) == c["request_sha256"] for c in row["limits"]),
                    "different recombined HTTP request")
            packet = row, elf, verified(row["stdin"].encode(), row["input_sha256"])
            oracle = verified(row["oracle"].encode(), row["oracle_sha256"])
            yield (*packet, oracle) if with_oracle else packet
