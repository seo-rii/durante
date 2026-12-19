"""Recover only the four new lazy_snapshot pairs from connectivity_latency.

One SMT-off Milan boot supplied three wait4 samples per input, including
setarch startup. There was no live 64 ms deadline in these trials. The
earlier Aonohako panel supplies the inputs and oracles, never CPU labels.
"""
from io import BytesIO
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import default_model as model, worker_holdout as worker
from .archive_panel import digest, verified
from .working_set import registered
from collect import require, uint


ROOT = "connectivity_latency/"
CLOUD = "007b5847bc596a43d0832cb63b63c0ff5c79884e94cbe82e394c7dd6f9423648"
REFERENCE = "4d9c18cde1e1c5ce554b2bce07e25fb9e978fe7a9ca51a276712deff91725855"
GRAPHS = ("dc-ordered", "dc-shuffled", "dc-braided", "dc-tree")
SOLVER = "lazy_snapshot"


def checked(rows):
    """Verify archived specs without a compiler, Git or the source repositories."""
    require(type(rows) is list and model.fingerprint(rows) == REFERENCE
            and all(type(row["gce_samples_ns"]) is list for row in rows), "changed snapshot references")
    return rows


def native_samples(trials, expected, fit_hash, forecast_hash):
    # The first 216 trials instrumented six previous solvers. The next 36
    # instrumented lazy_snapshot. Only the final 12 ran the new ELF natively.
    require(len(trials) == 264 and all(t["mode"] != "native" for t in trials[:252]),
            "different snapshot trial count or mode")
    samples = {name: [] for name in GRAPHS}
    index = 252
    previous = trials[index - 1]["end_ns"]
    for rep in range(3):
        order = GRAPHS[rep:] + GRAPHS[:rep]
        for name in (order[::-1] if rep == 1 else order):
            row = trials[index]
            ns = 1000 * sum(uint(row[k], k) for k in ("user_us", "system_us"))
            require((uint(row["index"], "index"), uint(row["rep"], "rep"), row["graph"],
                     row["solver"], row["mode"]) == (index, rep, name, SOLVER, "native")
                    and "features" not in row and row["stdout_sha256"] == expected[name]
                    and row["fit_sha256"] == fit_hash and row["forecast_sha256"] == forecast_hash
                    and previous <= uint(row["start_ns"], "start_ns") < uint(row["end_ns"], "end_ns")
                    and uint(row["cpu_ns"], "cpu_ns") == ns > 0, "wrong native snapshot trial")
            samples[name].append(ns)
            previous = row["end_ns"]
            index += 1
    return samples


def journal(cloud, expected):
    receipt = cloud["raw"]
    require(receipt["local_sha256"] == receipt["remote_sha256"]
            and cloud["registration"]["rows"] == receipt["rows"] == 264, "different snapshot capture")
    raw = registered(ROOT + "evidence/guest.tar.gz", receipt["local_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        def read(name):
            return archive.extractfile("output/" + name).read()

        place = model.decode_report(read("platform.json"))
        require(place["affinity"] == [1] and place["siblings"] == "1"
                and place["boot_sha256"] == receipt["boot_sha256"] and place["model"] == "AMD EPYC 7B13",
                "different snapshot CPU or boot")
        trials = list(map(model.decode_report, read("trials.jsonl").splitlines()))
        return native_samples(trials, expected, digest(read("fit.json")), digest(read("forecast.json")))


def registration(sources: Path, libdir=None):
    """Yield (spec, ELF, stdin, expected stdout) with all payloads as bytes."""
    cloud = model.decode_report(registered(ROOT + "evidence/cloud.json", CLOUD))
    proof, machine = cloud["registration"], cloud["platform"]
    reg = model.decode_report(registered(ROOT + "registration.json", proof["registration_sha256"]))
    require(proof["remote_head"] == proof["commit"] == cloud["attempt"]["commit"]
            and proof["payload_sha256"] == reg["archive_sha256"] == cloud["attempt"]["payload_sha256"]
            and machine["cpu_platform"] == "AMD Milan" and machine["threads_per_core"] == 1
            and machine["machine_type"] == "n2d-standard-4" and cloud["guest_exit"]["returncode"] == 0,
            "different snapshot registration or platform")
    files = {item["file"]: item["sha256"] for item in reg["files"]}
    require(len(files) == len(reg["files"]), "duplicate snapshot file")
    for name in ("guest.py", "study.py"):
        registered(ROOT + name, files[name])
    src = registered(ROOT + "lazy_snapshot.cpp", reg["lazy_source_sha256"])

    docs = worker.metadata(sources, worker.DC)
    boots = docs["evidence/infrastructure.json"]
    require(reg["aonohako_transfer_payload_sha256"] == docs["registration.json"]["archive_sha256"]
            and reg["native_archives"] == {b: boots[b]["raw_sha256"] for b in ("primary", "repeat")},
            "different connectivity panel")
    cases = {name: item for name, _, _, item, _ in worker.graphs(sources, worker.DC, docs)}
    require(cases.keys() == set(GRAPHS), "different snapshot graphs")
    inputs = {g: verified(cases[g]["stdin"].encode(), files["inputs/" + g]) for g in GRAPHS}
    outputs = {g: cases[g]["expected_stdout"].encode() for g in GRAPHS}
    expected = {g: digest(outputs[g]) for g in GRAPHS}
    samples = journal(cloud, expected)
    binary = files["bin/" + SOLVER]
    rows = checked([dict(case="snapshot/" + g, problem="dynamic-connectivity", solver=SOLVER,
                         language="CPP20", source_sha256=reg["lazy_source_sha256"], binary_sha256=binary,
                         input_sha256=files["inputs/" + g], expected_sha256=expected[g],
                         gce_samples_ns=samples[g]) for g in GRAPHS])

    opts = [] if libdir is None else ["-B" + str(libdir) + "/", "-L" + str(libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp) / "lazy_snapshot.cpp", Path(tmp) / SOLVER
        source.write_bytes(src)
        subprocess.run(["g++", *opts, "-std=c++20", "-O2", "-pipe", "-static", "-s",
                        "-Wl,--build-id=none", source, "-o", target], check=True)
        elf = verified(target.read_bytes(), binary)
    for row, name in zip(rows, GRAPHS, strict=True):
        yield row, elf, inputs[name], outputs[name]
