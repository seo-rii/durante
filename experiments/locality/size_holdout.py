"""Fresh inputs to 17 existing static C++ ELFs on independent Milan boots.

The capacity guests reversed their complete schedule on the repeat boot.
Only native wait4 receipts with one matching direct exec on CPU1 contribute
labels. The size guest used the same five-native/three-counted schedule on
both boots. None of these standalone launches represents a judge verdict.

Keep only inputs absent from earlier registrations. This excludes small
and large in narrow_feedback, et in crossed_byte_store, long in maxsub_floor
and all paths and coins in contest_size_clock. The edit_width study reused
the same pairs, including identical full16 and s16a64 ELFs. Use only the
later de-duplicated narrow_feedback registration. Mark both ct pairs used
in the original store-price fit before evaluating the frozen model.
editB transposes editA,
and the three size inputs are stream prefixes, not independent problems.
"""
import ast
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import tarfile
import tempfile
from typing import NamedTuple

from . import deadline_holdout as deadline, default_model as model, envelope_holdout as envelope
from . import margin_holdout as margin, order_holdout, orders, paired_limits as paired
from . import relaxation_holdout, shape_holdout as shape, worker_holdout as worker
from .archive_panel import digest, verified
from .order_holdout import comparisons as comparisons
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "size-holdout.json.gz"
REFERENCE = "147d2b76ef981a166e44ae1d01dc8ba41a9bd649c31613387e14a7edb69fa139"
PRIOR = "df88125d619f500fd0e7a93b8c05b261ee2d928f5901b4fd36595ec7b5beacf0"
ENROLLMENT = "0e5f13b74da3df55d13c6167fcf508f36404d77d481e63254ea923c0472a8d92"
ROOT = "capacity_misses/"
NARROW, CROSS, MAXSUB, SIZE = "narrow_feedback", "crossed_byte_store", "maxsub_floor", "contest_size_clock"


class Acquisition(NamedTuple):
    patterns: tuple[str, ...]
    repetitions: int
    day: str
    guest: str
    commit: str
    registration: str
    cloud: str


CAPACITY = {
    NARROW: Acquisition(
        ("new",), 5, "2026-11-29", "coin_reuse", "1cb80a58f90f6a80062361dfddb983882019b4d1",
        "87f4eaa94e58f550418ddc769747044d9a9a058288ea4ca91d3eb80a4890ef2a",
        "e47d86e8c7ff6f05089e45f98b5903c69fc9a3a7c0e63248821a47b7b2befeef"),
    CROSS: Acquisition(
        ("ct", "coin4", "coin9", "editA", "editB"), 5, "2026-11-28", "coin_latency_reuse",
        "b71684b58e23bea7ebf8cd7456631ce1651d8e9d",
        "25572005b0b6e6a91665954373742c23fbdc3e9dbad96bf1695f6d79f863f06f",
        "a6775e46e5f3c898563746b29feaa37a68359229cc8f8025001aaf9af6e80c0b"),
    MAXSUB: Acquisition(
        ("short",), 7, "2026-11-28", "order_statistics_transfer", "a3605470692248ef20751ddf593cc268f1084a0f",
        "c5878b2bf35e103339e34004a863e802af718441039b1b4ef86d99a7edc40e94",
        "c23568edc009772a1c031a0ebe6cdc39466badde8a714ed1e1955e96cd62844c"),
}
SIZE_PLAN = shape.Registration(
    18, 5, "32ab8eed01f040ee9cd6d7387da17f2e479a15cd",
    "0c3aad97e726d23456e7654b39cc5417af0680b08a7a8ef214fbc27111631107", shape.SIZE_ORACLE,
    "cccaaf319942a65e04c225c48c1ac23d2753d1880d980830861fb1f5b232d567",
    "15d12bae3e9fc6016aa7227e5fcc27dad8c99a49dbbb4cd68c4393045f08f630", stores_order=False)
SIZE_REPEAT = "ee6689a6f1a938a46e0eb8a88932366bada240eb"
LENGTHS = {"edit-small": 257, "edit-medium": 1283, "edit-large": 4609}
WIDTH_PLAN = "cb02e1473c3b6b704c3965169bd5a1400714c2025ed4940bf621b8a0fa3e6d49"
EDIT_ORACLE = "2a161fd71a43213386c6409a6b38796e5772af0502320321c60e78f6839477b8"
CROSS_GENERATOR = "18402809b47ce39983cd464f15c19b99dfe8e5f078e24d09b8fb0734a5eea118"
MAXSUB_GENERATOR = "81df8513ac203f89f5afdd974c882c40066a222a8156ae612f6e7a72c569371e"
# Reserved for the separate Aonohako deadline study, including other ELFs.
CUTOFF = {
    "06bb8154cea697cc39c37627617a0f0e47ca7dc3fa7cba6a2fa839676de50701",
    "c3d9bd84327f632ccc2f6cd59fa6cd6ef18f3b4973a8fe17dd87747630e73c67",
}
MYERS = "gce-v13-shared-graph-edit/block_myers.cpp"
MAXSUB_SRC = ROOT + MAXSUB + "/maxsub.cpp"
HASHES = {
    worker.DISTANCE: "c8801fc02f74d63828d65aaa8ddcb47333fd9f5d78244db21bd2aeaf8dbd2c70",
    worker.WIDTH: "be24408206bc7981a9614552caf76d4670b071bc028c4f797aaae627fa38a576",
    envelope.MEMORY + "/narrow_table.cpp": "179088e01b14aa44b894b398e9768c59de62fe458473333f45d242f0764db3e6",
    ROOT + "coin_scale/coin.cpp": "cc56bf8fb3c01554f7a0fcaaaa9d81142dcff91e77a3bbe4290136f58a654a7b",
    ROOT + "coin_inner_store/accumulator.cpp": "543c3cd79c13face1e30f831768eb332999de4f1ba34a423e5f0aee4a2878d12",
    MAXSUB_SRC: "6b1f444c4da0edc2c0990190803f303422b5ae9b688458675b47ceccf351795a",
    MYERS: "0364e719a8ef8ebfa73ebbbd2416248fb34587ac1300da1f0083a5b3b6f5819b",
}
SOURCES = {
    "block-myers": (MYERS, []),
    "two-row": worker.SOURCES["two-row"],
    **{s: envelope.SOURCES[s] for s in ("one-row", "full16", "full-table", "antidiagonal")},
    **{s: envelope.SOURCES["small-" + s] for s in ("s16a32", "s16carry", "s32a32", "s32a64", "s32carry")},
    **{s: margin.SOURCES[s] for s in ("coin-first", "amount-first", "accumulator")},
    **{s: (MAXSUB_SRC, ["-DSOLVER_" + s.upper()]) for s in ("kadane", "prefix", "divide")},
}


def capacity_registration(panel):
    acquisition = CAPACITY[panel]
    path = ROOT + panel + "/"
    reg = model.decode_report(registered(path + "registration.json", acquisition.registration))
    payload = reg["payload"]
    plan = model.decode_report(registered(path + "frozen.json", payload["plan.json"]))
    registered(ROOT + "milan/guest.sh", payload["guest.sh"])
    registered(ROOT + "graph_stage_cost/guest.py", payload["base_guest.py"])
    registered(ROOT + acquisition.guest + "/guest.py", payload["guest.py"])
    protocol = plan["protocol"]
    require(protocol["modes"]["native"] == [] and protocol["rounds"].count("native") == acquisition.repetitions
            and all(payload[k] == v for k, v in plan["clients"].items()), "different capacity controls")
    if panel == CROSS:
        require("primary training pairs (ct amount-first / coin-first and et full-table / two-row)"
                in protocol["price"], "different original calibration")
    for name, case in plan["cases"].items():
        require(case["stdin"] == "inputs/" + name.split("-", 1)[0]
                and payload[case["stdin"]] == case["stdin_sha256"] and payload["bin/" + name] == case["elf_sha256"],
                "different size payload")
    if panel == NARROW:
        width = model.decode_report(registered(ROOT + "edit_width/frozen.json", WIDTH_PLAN))
        require(width["flags"] == orders.FLAGS and width["source_sha256"] == HASHES[worker.WIDTH]
                and width["source_artifacts"][-1] == EDIT_ORACLE
                and all(width["cases"][k] == c for k, c in plan["cases"].items())
                and all(width["cases"][p + "-s16a64"] == plan["cases"][p + "-full16"] for p in protocol["inputs"]),
                "different width controls or duplicate ELF")
    elif panel == CROSS:
        registered(ROOT + "coin_reuse/guest.py", payload["reuse_guest.py"])
    else:
        require(plan["flags"] == orders.FLAGS and plan["source_sha256"]["maxsub.cpp"] == HASHES[MAXSUB_SRC]
                and plan["source_sha256"]["inputs.py"] == MAXSUB_GENERATOR, "different maxsub sources")
    return reg, plan


def check_host(seen, day, start, vm, instance, disk, boot):
    started = datetime.fromisoformat(start)
    created = datetime.fromisoformat(vm["created_at"])
    require(started.astimezone(timezone.utc).date().isoformat() == day and started <= created
            and vm["image"] == "debian-12-bookworm-v20261117" and uint(vm["threads_per_core"], "threads") == 1,
            "different size boot date or image")
    for kind, identity in (("instance", instance), ("disk", disk), ("boot_sha256", boot)):
        require(identity and (kind, identity) not in seen, "reused size host")
        seen.add((kind, identity))


def capacity_samples(panel, plan, phase, trials, trace, *, acquisition=None):
    acquisition = acquisition or CAPACITY[panel]
    fields = {"index", "case", "arm", "pid", "exit_code", "stdout_sha256", "user_us", "system_us"}
    if panel == MAXSUB:
        fields.add("client_sha256")
    for trial in trials:
        if panel == MAXSUB:
            client = plan["protocol"]["clients"][trial["arm"]]
            require(trial["client_sha256"] == plan["clients"][client], "different registered maxsub control")
        if trial["arm"] == "native":
            require(set(trial) == fields, "unexpected native size receipt")
    require(phase in orders.BOOTS, "unknown size boot")
    return relaxation_holdout.samples(plan, phase, trials, trace, repetitions=acquisition.repetitions)


def capacity_journal(panel, reg, plan, phase, host, seen, *, acquisition=None):
    acq = acquisition or CAPACITY[panel]
    require(host["registration_commit"] == acq.commit and uint(host["exit"], "exit") == 0, "different size commit")
    check_host(seen, acq.day, host["started_at"], host["platform"], host["instance_id"], host["boot_disk_id"],
               host["boot_sha256"])
    raw = registered(ROOT + panel + "/evidence/" + phase + ".tar.gz", host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        trials = list(map(model.decode_report, archive.extractfile("output/trials.jsonl")))
        trace = archive.extractfile("output/exec-trace.txt").read().decode()
    order_holdout.verify_host(phase, host, reg, place, len(trials))
    require(place["cpus"] == [1], "different size CPU")
    return capacity_samples(panel, plan, phase, trials, trace, acquisition=acq)


def size_journal(reg, phase, seen):
    # Both boots used the same registration. The second commit added the
    # repeat acquisition and placed its journal in a separate subdirectory.
    evidence = SIZE + ("/evidence" if phase == "primary" else "/evidence/repeat")
    plan = SIZE_PLAN if phase == "primary" else SIZE_PLAN._replace(commit=SIZE_REPEAT)
    host = model.decode_report(registered(evidence + "/cloud.json", getattr(plan, phase)))
    check_host(seen, "2026-11-29", host["attempt"]["started_at"], host["platform"], host["identity"]["instance"],
               host["identity"]["disk"], host["raw"]["boot_sha256"])
    return shape.journal(SIZE, reg, phase, host, plan, evidence=evidence)


def enrollment(sources=None, *, prior=None):
    """Freeze the entire selection from the registrations before opening any trial archive."""
    if prior is None:
        prior = shape.enrolled_pairs(sources)
    require(len(prior) == 3261 and model.fingerprint(sorted(prior)) == PRIOR, "different earlier size pairs")
    binaries, previous = {b for b, _ in prior}, {h for _, h in prior}
    rows, registrations = [], {}

    def add(panel, name, solver, problem, binary, stdin, expected, generator):
        require(binary in binaries and stdin not in previous | CUTOFF, "reused size input or unknown ELF")
        rows.append(dict(case=f"{panel}/{name}/{solver}", panel=panel, language="CPP20", problem=problem,
                         pattern=name, solver=solver, source_sha256=HASHES[SOURCES[solver][0]],
                         original_split="training" if panel == CROSS and name == "ct" else None,
                         generator_sha256=generator, binary_sha256=binary, input_sha256=stdin, expected_sha256=expected))

    for panel, acq in CAPACITY.items():
        registrations[panel] = capacity_registration(panel)
        _, plan = registrations[panel]
        for key, c in plan["cases"].items():
            name, solver = key.split("-", 1)
            if name not in acq.patterns:
                require(c["stdin_sha256"] in previous, "unexpected excluded capacity input")
                continue
            if panel == MAXSUB:
                problem, generator = "maxsub-floor", MAXSUB_GENERATOR
            elif panel == CROSS and "base" in plan["protocol"]["inputs"][name]:
                problem, generator = "3610093", CROSS_GENERATOR
            else:
                problem, generator = "2879", EDIT_ORACLE
            add(panel, name, solver, problem, c["elf_sha256"], c["stdin_sha256"], c["expected_sha256"], generator)
    registrations[SIZE] = shape.registration(SIZE, SIZE_PLAN)
    reg, files = registrations[SIZE]
    for c in reg["cases"]:
        name, solver = c["case"], c["solver"]
        stdin, expected = files["inputs/" + name], reg["expected"][name]
        require(c["input_sha256"] == stdin and c["stdout_sha256"] == expected, "different size manifest")
        if name not in LENGTHS:
            require(stdin in previous, "unexpected excluded size input")
            continue
        require(c["problem"] == "2879" and c["input_size"] == LENGTHS[name], "different edit length")
        add(SIZE, name, solver, c["problem"], files["bin/" + solver], stdin, expected, shape.SIZE_ORACLE)
    pairs = {(r["binary_sha256"], r["input_sha256"]) for r in rows}
    require(len(pairs) == len(rows) == 33 and model.fingerprint(sorted(pairs)) == ENROLLMENT,
            "different size enrollment")
    return rows, registrations


def build_sources(sources):
    files = {}
    for path, sha in HASHES.items():
        raw = paired.source("maxsub-floor") if path == MAXSUB_SRC else margin.source(sources, path)
        files[path] = verified(raw, sha)
    return files


def functions(path, script, names):
    """Extract only the registered pure generators, never their compiler or solver invocations."""
    tree = ast.parse(script, filename=path)
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {}
    exec(compile(tree, path, "exec"), ns)
    return ns


def workloads(sources):
    path = "gce-v13-edit-distance/prepare.py"
    tools = functions(path, verified(deadline.read(sources, path), EDIT_ORACLE), ("text", "bit_distance"))
    width = model.decode_report(registered(ROOT + "edit_width/frozen.json", WIDTH_PLAN))
    crossed = capacity_registration(CROSS)[1]["protocol"]["inputs"]
    specs = {"new": width["protocol"]["inputs"]["new"], **{k: crossed[k] for k in CAPACITY[CROSS].patterns}}
    path = ROOT + CROSS + "/prepare.py"
    generate = functions(path, registered(path, CROSS_GENERATOR), ("input_cases",))["input_cases"]
    cases = {k: (data.encode(), answer.encode())
             for k, (data, answer) in generate({"inputs": specs}, {}, tools).items()}
    path = ROOT + MAXSUB + "/inputs.py"
    ns = {}
    exec(compile(registered(path, MAXSUB_GENERATOR), path, "exec"), ns)
    args = ns["workload"]("short")
    cases["short"] = ns["encode"](*args), ns["answer"](*args)
    sizes = shape.corpus(SIZE, shape.SIZE_ORACLE)
    for name, length in LENGTHS.items():
        data, answer = sizes.edit_input(length)
        cases[name] = data.encode(), f"{answer}\n".encode()
    return cases


def verify_workloads(rows, sources):
    cases = workloads(sources)
    require(set(cases) == {r["pattern"] for r in rows}, "different size workloads")
    for row in rows:
        data, answer = cases[row["pattern"]]
        verified(data, row["input_sha256"])
        verified(answer, row["expected_sha256"])
    return cases


def references(sources=None):
    rows, registrations = enrollment(sources)
    if sources is not None:
        build_sources(sources)
        verify_workloads(rows, sources)
        path = "gce-v13-edit-cutoff-cost/plan.json"
        cutoff = model.decode_report(verified(deadline.read(sources, path),
            "362a0c5520f0d83f02d3afa13752e1a6cb6ef93a78ba1e2262a2ae569c4f86a3"))
        require({digest(c["stdin"].encode()) for c in cutoff["inputs"].values()} == CUTOFF, "different cutoff study")
    seen = set()
    for panel, (reg, plan) in registrations.items():
        if panel == SIZE:
            first, second = [size_journal(reg, phase, seen) for phase in orders.BOOTS]
        else:
            cloud = model.decode_report(registered(ROOT + panel + "/evidence/cloud.json", CAPACITY[panel].cloud))
            first, second = [capacity_journal(panel, reg, plan, phase, cloud[phase], seen) for phase in orders.BOOTS]
        for row in rows:
            if row["panel"] == panel:
                key = row["pattern"], row["solver"]
                if panel != SIZE:
                    key = "-".join(key)
                row.update(gce_samples_ns=first[key], peer_samples_ns=second[key])
    require(model.fingerprint(rows) == REFERENCE, "different size references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different size holdout")
    require(args.sources is not None, "supply the pinned Aonohako sources")
    sources = build_sources(args.sources)
    cases = verify_workloads(rows, args.sources)
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                name, defines = SOURCES[row["solver"]]
                src = Path(tmp) / Path(name).name
                src.write_bytes(sources[name])
                binaries[key] = order_holdout.build(args, src, [*orders.FLAGS, *defines], key)
            data, answer = cases[row["pattern"]]
            packet = row, binaries[key], data
            yield (*packet, answer) if with_oracle else packet
