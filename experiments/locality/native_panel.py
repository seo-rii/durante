#!/usr/bin/env python3
"""Collect one plain-clock observation per registered Aonohako binary/input."""
import argparse
import base64
import collections
import gzip
from hashlib import file_digest
from io import BytesIO
import json
import lzma
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.locality.benchmark import CLIENT, Case, measure, overhead, sha

# The archived clients are executable. Only run binaries in the original
# requests after checking the registration and each nested digest.
MANIFESTS = {
    # SHA-256 of the eight binary SHA-256 digests in shard order.
    "atlas": "a4dd0e59e89b1bba4b3ee99a521ec4b28f166cd6dd845c7b80ea73457835a161",
    "fresh": "9c3d6d712924d1b11c8eed8671aff95275de5d206cc1b3106f6b020d7f88ee8a",
    "refine": "3a288d0714a49be77c3781ca5dbc808e1b697d5829dbbf53358a2f07fd885f8c",
    "expanded": "85b5fceaca4bfb7e5d8ca396e9b03bbaacbe6255bbdc4a62cf6eacf80ff8409c",
    "long": "f3efc0e67be22870f8049a0d000941d53977c4e4a94ea6361be8518b0e90b730",
    "transfer": "d1c7d19e91993c3ba22a043bb7a0a2ccff7e9de191e1200f41d845a0ade909b4",
    "parallel": "23b2efc7cf2453bd096d19f6fe9dd5ceca0fe9596759728f24b22508066f25f1",
}
REFERENCES = {
    "atlas": "98efe4c785612eb7e9dc100df9f82c08b84383ea46eab9357a132ca8057cfb9e",
    "fresh": "88ef55afd9c869793133018bf47668f75561e0ffd92ee89bb1a6951f7e6fe4c3",
    "refine": "4ef330614ee210f242654e44b7ea13b18781552ac20422958db37bc2c8e15724",
    "expanded": "e219eacfbd4c6481e8d674911d4709d1bf73f8a9ae20e78d4c8aea59395ec032",
    "long": "1634b1b0183b6c4ae2dc7da9cda606cc19ad4f67ec405819ebca19421a5fbe8d",
    "transfer": "c222effa57221d1daa6375f776ce2dd0c37e046359e2f481d5f14cef2cdbd4db",
    "parallel": "42658204134fa30bfc47cadf868343802bdf34e42dcb31957fc168a9c0e34f35",
}
EXPECTED = {"atlas": 512, "fresh": 128, "refine": 128, "expanded": 80, "long": 40,
            "transfer": 96, "parallel": 64}
TRANSFER = ("transfer", "parallel")


def check(condition, issue):
    if not condition:
        raise ValueError(issue)


def frozen(data, digest):
    check(sha(data) == digest, f"expected SHA-256 {digest}")
    return data


def parallel_receipts(root, trials):
    """Bind the new timing holdout to its original server responses and host."""
    folder = root / "final/gce"
    registration = "537d5f2c94ee3cc1e8889314c5b5320dd4b0e6ce8eb0cc0126011eaed899e752"
    plan = json.loads(frozen((root / "gce/native-parallel.registration.json").read_bytes(), registration))
    identity = json.loads(frozen((folder / "identity.json").read_bytes(),
                                 "30d877807621a0119a138e1ae07e55ec5e3395c22fcc1085af0613ce123c3447"))
    platform = json.loads(frozen((folder / "platform.json").read_bytes(),
                                 "50fde3331fa0ede3550a4bda455dd3376ad8f39c50392cc9aef06ee32885b19a"))
    bodies = frozen((folder / "raw-sse.jsonl.gz").read_bytes(),
                    "9b3c7d1ee036b82cc713d6f1268bb6faf3b632b18a2a5e822fff1788c727fab8")
    check(identity["registration_sha256"] == registration
          and plan["request_manifest_sha256"] == identity["request_manifest_sha256"] == MANIFESTS["parallel"]
          and platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1,
          "wrong parallel registration or native host")
    verify_receipts(identity, trials, bodies)


def verify_receipts(identity, trials, bodies):
    with gzip.open(BytesIO(bodies)) as stream:
        for trial, line in zip(trials, stream, strict=True):
            row, receipt = json.loads(trial), json.loads(line)
            body = receipt["response_body"].encode()
            check(receipt["ordinal"] == row["ordinal"] and len(body) == row["sse_bytes"]
                  and sha(body) == row["sse_sha256"] and row["cpu_ns"] == row["accounting"]["wait_target_ns"]
                  and all(row[k] == identity[k] for k in ("registration_sha256", "boot_id",
                                                           "server_sha256", "runtime_bundle_sha256")),
                  "changed native timing receipt")


def timings(args, panel, cases):
    if panel in ("atlas", "fresh", "refine"):
        path = getattr(args, panel) / "reference/released-labels.json"
        labels = json.loads(frozen(path.read_bytes(), REFERENCES[panel]))["reference"]
        samples = {}
        for name, spec in cases.items():
            key = spec["request_sha256"]
            row = labels[key]
            shard = "panel" if panel == "refine" else spec.get("shard", "fresh")
            check(row["shard"] == shard and row["case_id"] == name and
                  row["request_sha256"] == key and
                  row["median_ns"] == sorted(row["samples_ns"])[3], name + ": invalid reference")
            samples[name] = row["samples_ns"]
        return samples
    if panel in TRANSFER:
        raw = (getattr(args, panel) / "final/gce/trials.jsonl.gz").read_bytes()
    else:
        rel = ("component-confirmation240/results/timing-observations.json" if panel == "expanded"
               else "component-long-mixed100/evidence/gce/trials.jsonl.xz")
        raw = subprocess.check_output(["git", "-C", args.aonohako, "show", f"HEAD:docs/durante/{rel}"])
    frozen(raw, REFERENCES[panel])
    if panel == "expanded":
        rows = {r["case_id"]: r for r in json.loads(raw)["cases"]}
        check(all(rows[k]["request_sha256"] == v["request_sha256"] for k, v in cases.items()),
              "different expanded requests")
        return {k: rows[k]["gce_samples_ns"] for k in cases}

    decompress = lzma.decompress if panel == "long" else gzip.decompress
    trials = decompress(raw).splitlines()
    if panel == "parallel":
        parallel_receipts(args.parallel, trials)
    return registered_samples(cases, trials, MANIFESTS[panel])


def registered_samples(cases, trials, manifest):
    """Join completed native wait4 trials to exact registered requests."""
    samples = collections.defaultdict(dict)
    for line in trials:
        row = json.loads(line)
        name = row["case"]
        if row["language"] not in ("CPP20", "RUST2024"):
            continue
        spec = cases[name]
        check(row["valid"] and row["status"] == "Accepted" and row["mode"] == "ordinary"
              and row["language"] == spec["language"] and row["exit_code"] == row["stderr_bytes"] == 0
              and row["request_sha256"] == spec["request_sha256"]
              and row["request_manifest_sha256"] == manifest
              and row["input_sha256"] == spec["input_sha256"]
              and row["artifacts"] == spec["artifact_digests"]
              and row["stdout_sha256"] == spec["expected_sha256"] and not row["stdout_truncated"]
              and row["selected_source"] == "wait_rusage"
              and row["cpu_ns"] == row["wait_user_ns"] + row["wait_system_ns"] - row["rusage_baseline_ns"]
              and row["rep"] not in samples[name], name + ": bad native reference")
        samples[name][row["rep"]] = row["cpu_ns"]
    check(set(samples) == set(cases) and all(sorted(v) == list(range(1, 8)) for v in samples.values()),
          "incomplete reference")
    return {k: [v[i] for i in range(1, 8)] for k, v in samples.items()}


def atlas_rows(root):
    paths = [root / "manifests" / f"new-{i:02d}.json" for i in range(8)]
    contents = [path.read_bytes() for path in paths]
    frozen(b"".join(bytes.fromhex(sha(b)) for b in contents), MANIFESTS["atlas"])
    for path, raw in zip(paths, contents):
        for row in json.loads(raw)["rows"]:
            # Fixed size tiers avoid selecting by CPU time.
            if row["tier"] in (4, 5) and row["language"] in ("CPP20", "RUST2024"):
                check(row["algorithm_bank"] in ("primary", "structures"), "unknown algorithm bank")
                yield dict(row, shard=path.stem)


def registrations(args, panel):
    root = getattr(args, panel)
    if panel == "atlas":
        rows = atlas_rows(root)
    elif panel == "refine":
        # The other rows rerun earlier submissions selected by error.
        data = frozen((root / "manifests/panel.json").read_bytes(), MANIFESTS[panel])
        rows = [r for r in json.loads(data)["rows"] if r["panel"] == "fresh"]
    else:
        index = root / (f"gce/native-{panel}.manifest.json" if panel in TRANSFER else
                        "reference/inputs/fresh.json" if panel == "fresh" else "manifest.json")
        manifest = json.loads(frozen(index.read_bytes(), MANIFESTS[panel]))
        rows = manifest["rows"] if panel == "fresh" else manifest["cases"]
    cases = {r["case_id"]: r for r in rows if r["language"] in ("CPP20", "RUST2024")}
    check(len(cases) == EXPECTED[panel], "incomplete " + panel)
    times = timings(args, panel, cases)
    for name, spec in cases.items():
        check(len(times[name]) == 7 and all(type(t) is int and t > 0 for t in times[name]), name)
        spec["gce_samples_ns"] = times[name]
    return cases


def checked_input(packet, spec):
    body = json.loads(frozen(gzip.decompress(packet), spec["request_sha256"]))
    check(body["lang"] == spec["language"] and body["entry_point"] == "Main" and
          len(body["binaries"]) == 1 and body["binaries"][0]["name"] == "Main", "invalid solver")
    binary = frozen(base64.b64decode(body["binaries"][0]["data_b64"], validate=True),
                    spec["artifact_digests"]["Main"])
    stdin = frozen(body["stdin"].encode(), spec["input_sha256"])
    oracle = frozen(body["expected_stdout"].encode(), spec["expected_sha256"])
    return binary, stdin, oracle


def unpack(packet, spec, target):
    binary, stdin, _ = checked_input(packet, spec)
    target.write_bytes(binary)
    target.chmod(stat.S_IRWXU)
    return Case(target, stdin, spec["expected_sha256"])


def execute(args, clients, target):
    # Keep the original panel assignment even for reused sources. No labels
    # or problem names enter the metered process.
    for panel in args.panels:
        cases = registrations(args, panel)
        folder = getattr(args, panel)
        if panel in ("fresh", "refine"):
            folder = folder / "panel/wires"
        archive = None
        if panel in TRANSFER:
            source = folder / f"gce/native-{panel}.requests.tar"
            if panel == "parallel":
                with source.open("rb") as stream:
                    check(file_digest(stream, "sha256").hexdigest() ==
                          "a37f83d57b4d8d74bbb8993e90cb9d9eaf207b46d56d7c66e80b7f6aeec1652f",
                          "changed parallel archive")
            archive = tarfile.open(source)
        try:
            for i, (name, spec) in enumerate(cases.items()):
                if panel == "atlas":
                    folder = args.atlas / spec["algorithm_bank"] / "wires"
                filename = name + ".json.gz"
                packet = (archive.extractfile(filename).read() if archive else
                          (folder / filename).read_bytes())
                case = unpack(packet, spec, target)
                order = list(clients)
                if bool(i % 2) != args.reverse:
                    order.reverse()
                runs = {arm: measure(name, case, arm, args.drrun, clients, True, timeout=900) for arm in order}
                row = runs["v15"]
                if "v14" in runs:
                    row["first"] = order[0]
                    row["v14"] = {k: v for k, v in runs["v14"].items() if k not in ("case", "arm")}
                if panel == "atlas":
                    row["split"] = spec["development_split"]
                if panel == "refine":
                    row["category"] = spec["category"]
                if panel in ("atlas", "fresh", "refine"):
                    row["tier"] = spec["tier"]
                yield dict(panel=panel, problem=spec["problem"], language=spec["language"],
                           request_sha256=spec["request_sha256"], input_sha256=spec["input_sha256"],
                           binary_sha256=spec["artifact_digests"]["Main"], source_sha256=spec["source_sha256"],
                           gce_samples_ns=spec["gce_samples_ns"], **row)
        finally:
            if archive:
                archive.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("drrun", "client", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    for key in ("aonohako", "v14", *MANIFESTS):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--panels", nargs="+", choices=MANIFESTS, default=["expanded", "long", "transfer"])
    parser.add_argument("--reverse", action="store_true", help="invert the v14/v15 run order")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    args = parser.parse_args()
    if len(set(args.panels)) != len(args.panels) or any(getattr(args, p) is None for p in args.panels):
        parser.error("supply each selected packet directory once")
    if set(args.panels) & {"expanded", "long"} and not args.aonohako:
        parser.error("supply the Aonohako checkout containing the reference records")
    check(args.cpu in os.sched_getaffinity(0), "CPU outside available affinity")
    # One registered stdout is 1,970,000 bytes. The ordinary microbench
    # harness only allows 64 KiB. The cap here applies to each stream.
    overhead.MAX_CAPTURE = 2 << 20
    host = overhead.host_identity(args.cpu)
    meta = dict(cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"], panels=args.panels,
                client_options=CLIENT, clock=True,
                aslr_disabled=bool(int(Path("/proc/self/personality").read_text(), 16) & 0x40000),
                drrun=sha(args.drrun.read_bytes()), client=sha(args.client.read_bytes()),
                core=sha((args.drrun.parent.parent / "lib64/release/libdynamorio.so").read_bytes()))
    if args.reverse:
        meta["reverse"] = True
    with tempfile.TemporaryDirectory() as tmp, args.output.open("x") as output:
        clients = {"v15": Path(tmp) / "libdurante.so"}
        shutil.copyfile(args.client, clients["v15"])
        if args.v14:
            clients["v14"] = Path(tmp) / "libdurant4.so"
            shutil.copyfile(args.v14, clients["v14"])
            meta["v14"] = sha(clients["v14"].read_bytes())
        os.sched_setaffinity(0, {args.cpu})
        print(json.dumps(meta), file=output, flush=True)
        for row in execute(args, clients, Path(tmp) / "Main"):
            print(json.dumps(row, separators=(",", ":")), file=output, flush=True)


if __name__ == "__main__":
    main()
