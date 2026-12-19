"""Three fresh inputs to known C++ ELFs from a pinned seven-round Milan run.

Only the native GCE helper supplies timings. The two registered inversion
requests repeat existing ELF/input pairs and supply a separate third boot.
The interpreter runs stay in the schedule but outside native-code scoring.
"""
import base64
from io import BytesIO
import json
from statistics import median
import tarfile

from . import contest, deadline_holdout as deadline, default_model as model, observations
from . import order_holdout, radix_holdout, revision
from .archive_panel import digest, verified
from collect import require, uint

ARCHIVE = model.HERE / "milan-transfer.json.gz"
REFERENCE = "045642aa61d9f34cbd4abee57b4469ce27013ff4fa70b613c0f4699ab45bbe77"
RADIX_SHA256 = "57f843aef999f7eeb1f6b3cbc2df9fca42917038bf0193dc19ddafa96603730b"
PANEL = "cloud-run-milan-native"
ROOT = PANEL + "/reference/"
REGISTRATION = "38613dc2241a415dc1f6e36d8e249eebceafc28d43a17afb569311ed7bb1a76c"
PARENT = "da522dc255fed34c712993fc7beccb1160dcf7e0899461b16f52c7d2b4095a71"
ARTIFACTS = "a58c1075cd8a42051c42566bf863ab2743beb7761a931ac792b13663e523be2b"
# Bind the boot, its placement and every raw trial, including the two interpreters.
EVIDENCE = "ce519d729b9ec168162b96dc46257ce7c2ca26060e5dfe6e131abd7fb78fe25b"
FRESH = ("long-bundles-2000", "dense-paths-heap-2000", "broad-rmq-table-2000")
RADIX = ("radix-2000", "radix-ties-2000")


def artifacts(sources):
    """The original seven requests share six archived programs."""
    raw = verified(deadline.read(sources, "cloud-run-live-quorum/target-artifacts.tar.xz"), ARTIFACTS)
    files = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:xz") as archive:
        for item in archive:
            require(item.isfile() and item.name not in files, "invalid Milan program archive")
            files[item.name] = verified(archive.extractfile(item).read(), item.name)
    return files


def request_sha(spec, program):
    # The GCE helper used the sorted compact JSON of native-cutoffs/guest.py.
    native = spec["language"] == "CPP20"
    artifact = dict(name="Main" if native else "Main.py", mode="exec" if native else "text",
                    data_b64=base64.b64encode(program).decode())
    return model.fingerprint(dict(lang=spec["language"], problem_id=spec["problem"], stdin=spec["stdin"],
                                  expected_stdout=spec["expected_stdout"], emit_logs=True, binaries=[artifact],
                                  limits=dict(time_ms=spec["limit_ms"], memory_mb=768, wall_time_ms=5000)))


def samples(cases, schedule, trials):
    names = list(cases)
    order = [[name, rep] for rep in range(7) for name in names[rep:] + names[:rep]]
    require(len(names) == 7 and schedule == order, "different Milan rotation")
    result = {name: [] for name in names}
    for i, ((name, rep), record) in enumerate(zip(order, trials, strict=True), 1):
        spec, native = cases[name], record["native"]
        require((record["case"], uint(record["ordinal"], "ordinal"), uint(record["rep"], "rep"),
                 record["body_sha256"]) == (name, i, rep, spec["body_sha256"]), "different Milan request")
        source, ns, _ = observations.cpu_sample(native)
        # The guest also checked stdout arriving as an SSE log before
        # recording the terminal frame, which can omit the output.
        require(source == "wait_rusage" and ns <= spec["limit_ms"] * 1_000_000
                and native["status"] == (contest.AC if spec["correct"] else contest.WA)
                and uint(native["exit_code"], "exit") == 0 and native["verdict_source"] == "stdout"
                and native.get("stdout", spec["solver_stdout"]) == spec["solver_stdout"]
                and not native.get("stdout_truncated") and not native.get("stderr_truncated")
                and not any(k.startswith("work_measurement") for k in native), "different native Milan completion")
        result[name].append(ns)
    return result


def recover(sources):
    names = ("registration.json", "guest.py", "platform.json", "identity.json", "trials.jsonl")
    blobs = {"reference/" + k: deadline.read(sources, ROOT + k) for k in names}
    blobs["evidence/protocol.json"] = deadline.read(sources, PANEL + "/evidence/protocol.json")
    require(model.fingerprint({k: digest(v) for k, v in blobs.items()}) == EVIDENCE, "different Milan evidence")
    reg = model.decode_report(verified(blobs["reference/registration.json"], REGISTRATION))
    host, identity, protocol = (model.decode_report(blobs[k]) for k in
                                ("reference/platform.json", "reference/identity.json", "evidence/protocol.json"))
    verified(blobs["reference/guest.py"], reg["guest_sha256"])
    verified(deadline.read(sources, "cloud-run-native-cutoffs/guest.py"), reg["native_guest_sha256"])
    verified((json.dumps(protocol, sort_keys=True) + "\n").encode(), reg["source_protocol_sha256"])
    require(identity["registration_sha256"] == REGISTRATION and identity["worker_endpoint"] == "/execute"
            and identity["cpu_affinity"] == [reg["cpu"]] == [identity["cpu"]] == [1]
            and identity["thread_siblings_list"] == "1" and identity["cpu_model"] == "AMD EPYC 7B13"
            and host["cpu_platform"] == "AMD Milan" and host["machine_type"] == reg["machine_type"] == "n2d-standard-4"
            and host["zone"] == reg["zone"] and host["threads_per_core"] == reg["threads_per_core"] == 1
            and reg["image"] == identity["image"] == protocol["image"]
            and reg["image"].endswith("@sha256:" + host["verified_oci_manifest_sha256"])
            and reg["server_sha256"] == identity["server_sha256"] == protocol["files"]["server"]["sha256"],
            "different Milan placement or worker")

    parent = model.decode_report(verified(deadline.read(sources, "cloud-run-native-cutoffs/registration.json"), PARENT))
    cases = {s["case"]: s for s in parent["cases"] if s["limit_ms"] == 2000}
    files = artifacts(sources)
    require(set(files) == {s["program_sha256"] for s in cases.values()} and cases.keys() == reg["cases"].keys(),
            "different Milan programs")
    for (name, spec), original in zip(cases.items(), protocol["cases"], strict=True):
        program = files[spec["program_sha256"]]
        verified(spec["stdin"].encode(), spec["input_sha256"])
        verified(spec["expected_stdout"].encode(), spec["stdout_sha256"])
        hashes = {k: spec[k] for k in ("input_sha256", "program_sha256", "body_sha256")}
        require(original == dict(hashes, case=name, stdin=spec["stdin"])
                and reg["cases"][name] == dict(hashes, solver_stdout_sha256=digest(spec["solver_stdout"].encode()))
                and spec["correct"] is (spec["expected_stdout"] == spec["solver_stdout"])
                and request_sha(spec, program) == spec["body_sha256"], "different Milan request identity")
    trials = map(model.decode_report, blobs["reference/trials.jsonl"].splitlines())
    return cases, files, samples(cases, reg["schedule"], trials)


def registrations(sources):
    cases, files, times = recover(sources)
    result = {}
    for name in (*FRESH, *RADIX):
        spec = cases[name]
        binary = files[spec["program_sha256"]]
        require(spec["language"] == "CPP20" and binary.startswith(b"\x7fELF"), "expected a C++ ELF")
        row = dict(case=PANEL + "/" + name, panel=PANEL, language="CPP20", problem=spec["problem"],
                   solver=spec["solver"], binary_sha256=spec["program_sha256"], stdin=spec["stdin"],
                   input_sha256=spec["input_sha256"], oracle=spec["expected_stdout"], output=spec["solver_stdout"],
                   oracle_sha256=spec["stdout_sha256"], expected_sha256=digest(spec["solver_stdout"].encode()),
                   request_sha256=spec["body_sha256"], limit_ms=spec["limit_ms"], gce_samples_ns=times[name])
        result[name] = row, binary, spec["stdin"].encode()
    return result


def references(sources):
    packets = registrations(sources)
    rows = [packets[name][0] for name in FRESH]
    previous = order_holdout.prior_pairs()
    known = {binary for binary, _ in previous}
    used = {stdin for _, stdin in previous}
    for panel in (order_holdout, radix_holdout):
        registered = revision.read(panel.ARCHIVE)["reference"]
        require(model.fingerprint(registered) == panel.REFERENCE, "different prior registrations")
        used.update(r["input_sha256"] for r in registered)
    require(all(r["binary_sha256"] in known and r["input_sha256"] not in used for r in rows),
            "expected new inputs to known Milan solvers")
    require(model.fingerprint(rows) == REFERENCE, "different Milan transfer references")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different Milan transfer inputs")
    packets = registrations(args.sources)
    for name, row in zip(FRESH, rows, strict=True):
        original, binary, stdin = packets[name]
        require(row == original, "different Milan transfer request")
        yield row, binary, stdin


def radix_samples(sources):
    packets = registrations(sources)
    prior = revision.read(radix_holdout.ARCHIVE)["reference"]
    require(model.fingerprint(prior) == radix_holdout.REFERENCE, "different original radix panel")
    keys = ("problem", "language", "solver", "binary_sha256", "stdin", "input_sha256",
            "output", "expected_sha256", "oracle", "oracle_sha256")
    times = []
    for name, original in zip(RADIX, prior, strict=True):
        row = packets[name][0]
        require(all(row[k] == original[k] for k in keys), "different radix submission")
        times.append(row["gce_samples_ns"])
    require(model.fingerprint(times) == RADIX_SHA256, "different third radix boot")
    return times


def comparisons(rows, estimates):
    return dict(hypothetical_10pct_limits=model.integer_limits(rows, estimates),
                native_medians_ns={r["case"]: median(r["gce_samples_ns"]) for r in rows})
