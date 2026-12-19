"""Check transfer and repeatability on two native acquisitions per request.

The 80 repeated development cases only compare native CPU samples.
The other 78 reuse algorithm families and have one ordinary v15 run each.
"""
import argparse
import gzip
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
from statistics import median
import tarfile
import tempfile

from . import benchmark, default_model as model, independent, native_panel as panel, revision, validation
from collect import require, uint

ARCHIVE = model.HERE / "peer.json.gz"
STANDALONE = model.HERE / "standalone21.json.gz"
STANDALONE_SHA256 = "4daaf77886dc15f8a8b8a991309cc3670c810e21df889c3832d6fc9ce16cafe6"
REPEAT, SENSITIVITY, MATRIX = "paced240", "native-sensitivity", "runtime-matrix"
# Each entry pins the peer request binding and both native evidence indexes.
PACKETS = {
    REPEAT: (80, "a36dd67ef06b1c6687b76a706efe68c551f0a8f9bbe74aacd50e07eca4d1c742",
             "45b2e1aaab8e1034d21154426254a9969b635d39c863774ac7e58f36bad22df4",
             "41a0a3ee6ba1aabbb0277a72ea26b9fa48164f38bd2bbfa24b4c5f77d5054d6b"),
    SENSITIVITY: (48, "f5004f6c3408c0b2ff209b61237d6f61090f11885af4a812c0f5ec9b123b5fd0",
                  "0ce8714ac760184edf7bbe5697ddf309b26a0e27a804cae5cb7a6eb754da2453",
                  "3320ec977a6be736e7330f04f0f14264c978a435522fb5c03148a894f7e40abc"),
    MATRIX: (30, "144a432ca34338d4e974a92f97cef34f5d22051f74782c8fdf9e89b9a741b374",
             "f2a4037fec7d059c57df620042ff4c0826a86fb94c6e102432b2f14883f263a2",
             "4e1f007d3ae1e1fcccc19e71c76d42a76453b09d9ac9b11b98197fecaacea479"),
}
REFERENCE = "f067800e9f4c11fc3dbc2e7f3b27d02a6f44829542d83cda1beff696d4531e52"


def native_acquisition(folder, expected, cases):
    digests = json.loads(panel.frozen((folder / "sha256.json").read_bytes(), expected))

    def read(name):
        return panel.frozen((folder / name).read_bytes(), digests[name])

    meta = json.loads(read("identity.json"))
    machine = json.loads(read("platform.json"))
    summary = json.loads(read("summary.json"))
    trials = gzip.decompress(read("trials.jsonl.gz")).splitlines()
    require(machine["cpu_platform"] == "AMD Milan" and machine["threads_per_core"] == 1
            and summary["completed"] == len(trials) and summary["failed"] == 0, "wrong native acquisition")
    panel.verify_receipts(meta, trials, read("raw-sse.jsonl.gz"))
    for ordinal, raw in enumerate(trials, 1):
        row = json.loads(raw)
        require(row["ordinal"] == ordinal and row["worker_nonce"] == summary["worker_nonce"],
                "bad native trial order or worker")
    manifest = meta["request_manifest_sha256"]
    samples = panel.registered_samples(cases, trials, manifest)
    identity = dict(boot=benchmark.sha(meta["boot_id"].encode()),
                    vm=benchmark.sha(machine["instance_id"].encode()),
                    worker=benchmark.sha(summary["worker_nonce"].encode()),
                    journal=digests["trials.jsonl.gz"], manifest=manifest,
                    registration=meta["registration_sha256"], server=meta["server_sha256"],
                    runtime=meta["runtime_bundle_sha256"])
    return identity, samples


def registrations(args):
    roots = {REPEAT: args.expanded, MATRIX: args.followup / MATRIX, SENSITIVITY: args.followup / SENSITIVITY}
    hosts, rows = {}, []
    for name, (size, binding_hash, first_hash, peer_hash) in PACKETS.items():
        def load(suffix, digest):
            return json.loads(panel.frozen((args.peer / (name + suffix)).read_bytes(), digest))

        binding = load(".binding.json", binding_hash)
        plan = load(".registration.json", binding["registration_sha256"])
        manifest = load(".manifest.json", binding["request_manifest_sha256"])
        cases = {r["case_id"]: r for r in manifest["cases"]}
        require(list(cases) == plan["case_order"] and len(cases) == len(manifest["cases"]) == size
                and plan["gce_repeats"] == 7, "changed native registrations")
        a, first = native_acquisition(roots[name], first_hash, cases)
        b, second = native_acquisition(args.peer / name, peer_hash, cases)
        original = plan["reference_acquisition"]
        require(a["journal"] == original["reference_journal_sha256"]
                and a["vm"] == benchmark.sha(original["instance_id"].encode())
                and a["manifest"] == original["request_manifest_sha256"]
                and b["manifest"] == binding["request_manifest_sha256"] == plan["request_manifest_sha256"]
                and a["registration"] == original["registration_sha256"]
                and b["registration"] == binding["registration_sha256"]
                and a["boot"] != b["boot"] and a["vm"] != b["vm"]
                and a["server"] == b["server"] == binding["server_sha256"]
                and a["runtime"] == b["runtime"] == binding["runtime_bundle_sha256"],
                "mismatched native receipts")
        hosts[name] = [a, b]
        for key, spec in cases.items():
            rows.append(dict(case=key, panel=name, problem=spec["problem"], language=spec["language"],
                             source_sha256=spec["source_sha256"], binary_sha256=spec["artifact_digests"]["Main"],
                             input_sha256=spec["input_sha256"], request_sha256=spec["request_sha256"],
                             expected_sha256=spec["expected_sha256"], gce_samples_ns=first[key],
                             peer_samples_ns=second[key]))
    return dict(hosts=hosts, rows=rows)


def transfer_rows(reference):
    require(model.fingerprint(reference) == REFERENCE, "changed peer registrations or reference")
    development = model.training()[1]
    exact = {r["case"]: r for r in development if r["panel"] == "expanded"}
    new = []
    for row in reference["rows"]:
        if row["panel"] == REPEAT:
            prior = exact.pop(row["case"])
            require(all(row[k] == prior[k] for k in (*model.IDENTIFIERS, "language", "gce_samples_ns")),
                    "different initial expanded timing")
        else:
            new.append(row)
    require(not exact and len(new) == 78, "incomplete repeat")
    for key in ("case", "binary_sha256", "request_sha256", "input_sha256"):
        require({r[key] for r in development}.isdisjoint(r[key] for r in new),
                "repeated development " + key)
    # Names vary across languages. No problem holdout is claimed on the
    # six matrix families. The sensitivity panel even reuses source text.
    sources = {r["source_sha256"] for r in development}
    require(all((r["source_sha256"] in sources) == (r["panel"] == SENSITIVITY) for r in new),
            "unexpected source reuse")
    return new


def capture(args):
    reference = registrations(args)
    new = transfer_rows(reference)
    host = benchmark.overhead.host_identity(args.cpu)
    os.sched_setaffinity(0, {args.cpu})
    engine = revision.engine()
    observations = []
    benchmark.overhead.MAX_CAPTURE = 2 << 20
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clients = {"v15": work / "libdurante.so", "v14": args.v14}
        shutil.copyfile(args.client, clients["v15"])
        independent.verify_installation(args, clients, engine)
        for name in (SENSITIVITY, MATRIX):
            path = args.peer / (name + ".requests.tar")
            binding = panel.frozen((args.peer / (name + ".binding.json")).read_bytes(), PACKETS[name][1])
            cases = [r for r in new if r["panel"] == name]
            with path.open("rb") as stream:
                require(file_digest(stream, "sha256").hexdigest() == json.loads(binding)["artifact_bundle_sha256"],
                        "different peer archive")
            with tarfile.open(path) as archive:
                require(archive.getnames() == [r["case"] + ".json.gz" for r in cases], "different case order")
                for spec in cases:
                    key = spec["case"]
                    packet = archive.extractfile(key + ".json.gz").read()
                    original = dict(spec, artifact_digests={"Main": spec["binary_sha256"]})
                    case = panel.unpack(packet, original, work / "Main")
                    run = benchmark.measure(key, case, "v15", args.drrun, clients, True, timeout=900)
                    observations.append(revision.compact(spec, run))
        independent.verify_installation(args, clients, engine)
    return dict(engine=engine, cpu=args.cpu, kernel=host["kernel"], model=host["cpu"]["model name"],
                aslr_disabled=True, clock=True, client_options=benchmark.CLIENT,
                reference=reference, measurements=observations)


def validate(data):
    require(data["engine"] == revision.engine() and data["aslr_disabled"] is True
            and data["clock"] is True and data["client_options"] == ["-rep_bytes"]
            and uint(data["cpu"], "cpu") >= 0 and data["kernel"] and data["model"], "different peer client")
    new = transfer_rows(data["reference"])
    return revision.attach(new, data["measurements"])


def compare(rows, estimates):
    import numpy as np

    metrics = model.native.metric(rows, np.asarray(estimates) / 1e6, lambda _: True)
    result = {k: metrics[k] for k in ("n", "median_pct", "p95_pct", "p95_ms", "within_20pct", "within_30pct",
                                      "within_30pct_or_10ms", "within_10pct_or_5ms", "zero_within_10ms")}
    long = [abs(ns - target) * 10 <= 3 * target
            for row, ns in zip(rows, estimates, strict=True)
            if (target := median(row["gce_samples_ns"])) >= 100_000_000]
    result["at_least_100ms"] = dict(n=len(long), within_30pct=sum(long))
    return result


def score(data, prices=None):
    measured = validate(data)
    if prices is None:
        prices = validation.candidates()
    result = {}
    for name in PACKETS:
        source = data["reference"]["rows"] if name == REPEAT else measured
        first = [r for r in source if r["panel"] == name]
        second = [dict(r, gce_samples_ns=r["peer_samples_ns"]) for r in first]
        # Always use the second VM as denominator for this comparison.
        group = dict(first_vs_second=compare(second, [median(r["gce_samples_ns"]) for r in first]))
        if name != REPEAT:
            # Use each host median separately for accuracy. For the synthetic
            # deadlines require that *all* 14 CPU readings agree on both.
            combined = [dict(row, gce_samples_ns=row["gce_samples_ns"] + row["peer_samples_ns"])
                        for row in first]
            for method, estimates in validation.times(first, prices).items():
                both = sum(all(abs(ns - target) * 10 <= 3 * target
                               for target in (median(a["gce_samples_ns"]), median(b["gce_samples_ns"])))
                           for a, b, ns in zip(first, second, estimates, strict=True))
                group[method] = dict(first=compare(first, estimates), second=compare(second, estimates),
                                     both_within_30pct=both,
                                     synthetic_10pct=model.integer_limits(combined, estimates))
        result[name] = group
    return result


def standalone(aonohako):
    """The same 21 fixed C++ binaries and inputs under standalone wait4."""
    from .archive_panel import git, verified

    raw = verified(git(aonohako, "docs/durante/gce-v11-cpp20-accuracy/measurements.json.gz"),
                   "1a4448aac68a206896e16746c3776859b1bf66ebb391d623505c42c3b6a05fd0")
    study = model.decode_report(gzip.decompress(raw))
    host = study["platform"]
    require(host["cpu_platform"] == "AMD Milan" and host["threads_per_core"] == host["cpu"] == 1
            and host["affinity"] == [1], "different wait4 placement")
    rows = []
    for case in study["cases"]:
        trials = case["native"]
        require([t["rep"] for t in trials] == list(range(1, 8)) and all(
            t["exit_code"] == 0 and t["stdout_sha256"] == case["stdout_sha256"]
            and t["cpu_us"] == t["user_us"] + t["sys_us"] > 0 for t in trials), "invalid wait4 trial")
        rows.append(dict(case="v12/" + case["case_id"], source_sha256=case["source_sha256"],
                         binary_sha256=case["binary_sha256"], input_sha256=case["stdin_sha256"],
                         expected_sha256=case["stdout_sha256"], gce_samples_ns=[t["cpu_us"] * 1000 for t in trials]))
    return rows


def compare_boundaries(worker, direct, frozen):
    """Reuse one prediction for each pair of native timing boundaries."""
    from .reference_screen import whole_ms_gap

    require(model.fingerprint(direct) == STANDALONE_SHA256, "changed wait4 timings")
    index = {r["case"]: r for r in worker if r["panel"] == "v12"}
    require(len(index) == len(direct) == 21 and all(
        r["case"] in index and all(r[k] == index[r["case"]][k] for k in r if k != "gce_samples_ns")
        for r in direct), "mismatched native timing registrations")
    paired = [index[r["case"]] for r in direct]
    ns = [model.estimate_ns(model.features(r), frozen) for r in paired]
    diffs, changed = [], []
    gaps = 0
    for a, b, predicted in zip(direct, paired, ns, strict=True):
        x, y = a["gce_samples_ns"], b["gce_samples_ns"]
        first, second = median(x), median(y)
        diffs.append(second - first)
        gaps += whole_ms_gap(max(x), min(y)) or whole_ms_gap(max(y), min(x))
        if (10 * abs(predicted - first) <= 3 * first) != (10 * abs(predicted - second) <= 3 * second):
            changed.append(a["case"])
    return dict(worker=compare(paired, ns), standalone=compare(direct, ns), changed_30pct=changed,
                worker_slower=sum(d > 0 for d in diffs), median_worker_delta_ns=median(diffs),
                different_whole_ms_decision=gaps)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--standalone-from", type=Path, metavar="AONOHAKO",
                      help="check or rebuild the 21 paired standalone CPU labels from local Git history")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    for key in ("expanded", "followup", "peer", "v14", "client", "drrun"):
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    if args.standalone_from:
        direct = standalone(args.standalone_from)
        _, _, worker, *_ = revision.validate(revision.read())
        result = compare_boundaries(worker, direct, model.read_model())
        if args.archive == ARCHIVE:
            parser.error("specify a standalone --archive path")
        if args.archive.exists():
            require(model.fingerprint(revision.read(args.archive)) == STANDALONE_SHA256, "changed standalone archive")
        else:
            revision.write(args.archive, direct)
        print(json.dumps(result, indent=2))
        return
    if args.capture:
        if (args.archive.exists() or not all((args.expanded, args.followup, args.peer,
                                             args.v14, args.client, args.drrun))):
            parser.error("supply the three timing directories, both clients, launcher and a new archive")
        data = capture(args)
        validate(data)
        revision.write(args.archive, data)
    else:
        data = revision.read(args.archive)
    print(json.dumps(score(data), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
