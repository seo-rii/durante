"""Two new radix variants on the original Aonohako inversion input.

Use only the native off-limit requests for timing. The independent 203 ms
requests test the AC and WA decisions on each boot. The two solvers share
an input and source, so they represent one additional implementation family.
"""
from io import BytesIO
import json
from pathlib import Path
import tarfile
import tempfile

from . import deadline_holdout as deadline, default_model as model, margin_holdout as margin, order_holdout, peer
from .archive_panel import digest, verified
from collect import require, uint


ARCHIVE = model.HERE / "radix-holdout.json.gz"
REFERENCE = "38d899ccf61723e57cac0319a835c74581bb4867cc5e20b815c72cc56f82f463"
PANEL = "gce-v13-inversions-203"
REGISTRATION = "e729cac1f7f23db0f9d9c89c1f6b8519bf1f9a337df286ab297b03c6759414d2"
ORIGINAL = "b124d52ec7474fd8c136001623dc3e51f07bd14bd8f6a13e6e7d2487440830f3"
HEADER = deadline.PILOT + "generator.hpp"


def journal(sources, boot, host, reg):
    raw = verified(deadline.read(sources, f"{PANEL}/evidence/{boot}.tar.gz"), host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        records = archive.extractfile("output/trials.jsonl").read().splitlines()
        traces = list(map(model.decode_report, archive.extractfile("output/exec-trace.txt")))
    order_holdout.verify_host(boot, host, reg, place, len(records))
    require(place["affinity"] == [1] and place["cpuset"] == place["siblings"] == "1"
            and place["controller_sha256"] == reg["payload"]["controller"], "different radix CPU or controller")
    for i, (line, (ordinal, events)) in enumerate(zip(records, traces, strict=True)):
        trial = model.decode_report(line)
        require(uint(ordinal, "ordinal") == i == uint(trial["index"], "index"), "different radix trial order")
        if trial["arm"] != "native":
            continue
        identity = json.dumps(trial["cell"], separators=(",", ":"))
        require(trial["endpoint"] == "native" and reg["request_sha256"][identity] == trial["request_sha256"],
                "different radix request")
        margin.native_exec(events)
        yield trial, digest(line)


def attach(rows, protocol, boots):
    selected = {r["solver"]: r for r in rows}
    for boot, records in boots:
        for trial, sha in records:
            name, solver, ms, mode = trial["cell"]
            if solver not in selected:
                continue
            row = selected[solver]
            ample = mode == "off-limit"
            cell = row["ample"] if ample else row["limits"][0]
            require(name == protocol["case"] and mode in ("correct", "off-limit")
                    and ms == cell["limit_ms"] and trial["request_sha256"] == cell["request_sha256"],
                    "different radix cell")
            outcome = deadline.receipt(trial["result"], trial["stdout"], row, ms, ample)
            cell["trials"].append(dict(outcome, boot=boot, index=trial["index"], rep=uint(trial["rep"], "rep"),
                                       trial_sha256=sha))
    for row in rows:
        for cell in (row["ample"], *row["limits"]):
            require([(t["boot"], t["rep"]) for t in cell["trials"]]
                    == [(b, r) for b in deadline.BOOTS for r in range(3)], "missing native radix trial")
        times = [t["cpu_ns"] for t in row["ample"].pop("trials")]
        row.update(gce_samples_ns=times[:3], peer_samples_ns=times[3:])


def references(sources):
    names = ("registration.json", "evidence/infrastructure.json", "protocol.json")
    blobs = {k: deadline.read(sources, PANEL + "/" + k) for k in names}
    require(model.fingerprint({k: digest(v) for k, v in blobs.items()}) == REGISTRATION,
            "different radix registration")
    reg, hosts, protocol = map(model.decode_report, blobs.values())
    plan = model.decode_report(verified(deadline.read(sources, deadline.INVERSION + "/plan.json"), ORIGINAL))
    base = plan["cases"]["original-fast"]
    stdin, oracle = base["stdin"], base["expected_stdout"]
    verified(stdin.encode(), protocol["original_input_sha256"])
    verified(deadline.read(sources, HEADER), deadline.HEADERS[HEADER])
    verified(deadline.read(sources, PANEL + "/radix.cpp"), protocol["novel_source_sha256"])
    require(hosts["primary"]["boot_sha256"] != hosts["repeat"]["boot_sha256"], "repeated Milan boot")
    prior = order_holdout.prior_pairs()
    require(protocol["original_input_sha256"] in {s for _, s in prior}, "different original inversion input")
    rows = []
    for solver, spec in protocol["novel"].items():
        binary, output = spec["binary_sha256"], spec["stdout"]
        require(binary == reg["payload"]["bin/" + solver] and binary not in {b for b, _ in prior},
                "unregistered or reused radix solver")
        case = f"{PANEL}/{solver}"
        cells = []
        for label, ms, mode in (("ample", protocol["ample_ms"], "off-limit"),
                                ("contest", protocol["limit_ms"], "correct")):
            identity = json.dumps([protocol["case"], solver, ms, mode], separators=(",", ":"))
            cells.append(deadline.cell(case, label, ms, reg["request_sha256"][identity]))
        flags = plan["build"]["flags"] + ([spec["flag"]] if spec["flag"] else [])
        rows.append(dict(case=case, panel=PANEL, problem=protocol["problem_id"], solver=solver, language="CPP20",
                         flags=flags, source_sha256=protocol["novel_source_sha256"], binary_sha256=binary,
                         stdin=stdin, input_sha256=protocol["original_input_sha256"],
                         oracle=oracle, oracle_sha256=digest(oracle.encode()), output=output,
                         expected_sha256=digest(output.encode()), ample=cells[0], limits=cells[1:]))
    attach(rows, protocol, ((b, journal(sources, b, hosts[b], reg)) for b in deadline.BOOTS))
    require(model.fingerprint(rows) == REFERENCE, "different radix references")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different radix holdout")
    with tempfile.TemporaryDirectory() as tmp:
        def copy(name, sha):
            dest = Path(tmp) / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(verified(deadline.read(args.sources, name), sha))
            return dest

        copy(HEADER, deadline.HEADERS[HEADER])
        source = copy(PANEL + "/radix.cpp", rows[0]["source_sha256"])
        for row in rows:
            elf = order_holdout.build(args, source, row["flags"], row["binary_sha256"])
            require(all(margin.request_sha(row, elf, c["limit_ms"]) == c["request_sha256"]
                        for c in (row["ample"], *row["limits"])), "different radix HTTP request")
            yield row, elf, verified(row["stdin"].encode(), row["input_sha256"])


def comparisons(rows, estimates):
    repeat = [dict(r, gce_samples_ns=r["peer_samples_ns"]) for r in rows]
    return dict(deadline.comparisons(rows, estimates), repeat=peer.compare(repeat, estimates))
