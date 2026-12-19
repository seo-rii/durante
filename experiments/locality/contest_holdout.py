"""New inputs for seven known contest ELFs on standalone GCE Milan hosts.

Only the separate, uninstrumented wait4 rounds supply labels. Keep the
second boot of each repeated plan separate from its primary measurements.
"""
from hashlib import file_digest
from io import BytesIO
from itertools import groupby
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import default_model as model, native_holdout
from .archive_panel import digest, verified
from .native_holdout import comparisons as comparisons
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "contest-holdout.json.gz"
REFERENCE = "46cc2aeaebc30e11d3c09f14476401cebc7548857689b4e600838b6695440f6d"
# Original collection.json digests in acquisition order (primary, repeat).
STUDIES = {
    "contest-deadlines": ("6103062579bf578d7f7d057dbe575362fa2a7572226ac8c563848ce07447521d",),
    "contest-warm": ("6f17e872cbe9262dedb4c9f9dfab4462967ddd342edcf1b71b8025f93283aa63",
                     "26e69132494f3846007ede2fdc5c6797cef0263997a8a41f06f94d571d094e4e"),
    "contest-batch": ("ad6ea2b5b2a97a9fd699f0e6f7370c2c36348442a23d842755f053d31e35b490",
                      "296b91ddac35b5cc58e4d1386a00bf84eed5c77cba015dd5f52d13759b9f91e7"),
    "contest-scale": ("ce9316960882f96745d46008ce2a6e55acc8ab251ab08e4eb801faf7cbc72fb3",
                      "693d1e04f1ecc7edd2a2812059b48290b566edc1fec15cae864a4fc4f6a7d37f"),
}
# Both inputs in Aonohako's component-named-native registration, independent
# of which client last captured that panel.
NAMED = {"8b088af29a24f516cc504193bdeecf88732a283539b407b8e5971ba734021e9f",
         "93bc7151395e694487d9805dd909fd16a15f3f9f016cd29926554721a46f2890"}


def prior_inputs():
    seen = {stdin for _, stdin in native_holdout.prior_pairs()} | NAMED
    for panel, (path, pin) in native_holdout.STUDIES.items():
        record = model.decode_report(registered("results/gce-" + panel + "/collection.json", pin))
        plan = model.decode_report(registered(path, record["input_sources_sha256"]["experiments/" + path]))
        seen.update(digest(c["stdin"].encode()) for c in plan["cases"] if c["split"] == "holdout")
    return seen


def collection(panel, index):
    base = "results/gce-" + panel + ("-repeat/" if index else "/")
    record = model.decode_report(registered(base + "collection.json", STUDIES[panel][index]))
    return base, record


def files(base, record, *, inputs_only=False):
    """Hash each output once. Only capture needs the full stdin bytes."""
    prefixes = ("output/inputs/",) if inputs_only else ("output/inputs/", "output/summary.json", "output/native/")
    raw = registered(base + "output.tar.xz", record["output_sha256"])
    result = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:xz") as bundle:
        for m in bundle:
            if m.isfile() and m.name.startswith(prefixes):
                name = m.name.removeprefix("output/")
                require(name not in result, "duplicate native archive member")
                with bundle.extractfile(m) as stream:
                    result[name] = (stream.read() if inputs_only or name == "summary.json"
                                    else file_digest(stream, "sha256").hexdigest())
    return result


def samples(plan, plan_hash, receipts):
    report = model.decode_report(receipts["summary.json"])
    require(report["plan_sha256"] == plan_hash and len(report["affinity"]) == 1
            and uint(report["affinity"][0], "CPU") == 1 and report["cgroup_cpus"] == "1"
            and uint(report["steal_delta"], "steal") == 0, "different native plan or CPU")
    held = [c for c in plan["cases"] if c["split"] == "holdout"]
    result = {}
    for case in held:
        key = case["stdin_sha256"]
        require(receipts["inputs/" + key] == key, "different contest stdin")
        require(case["case_id"] not in result, "duplicate contest case")
        result[case["case_id"]] = []
    # shape_calibration.bench.native_rounds rotates the full holdout before
    # filtering, including previous anchors and the four already seen inputs.
    order = sorted(held, key=lambda c: digest(c["case_id"].encode()))
    require(order and len(report["native"]) == len(order) * plan["native_rounds"], "missing native round")
    for i, trial in enumerate(report["native"]):
        rep, slot = divmod(i, len(order))
        case = order[(rep + slot) % len(order)]
        path = f"native/{i:03d}/"
        ns = 1000 * (uint(trial["user_us"], "user") + uint(trial["sys_us"], "system"))
        require(uint(trial["sequence"], "sequence") == i and uint(trial["round"], "round") == rep + 1
                and trial["case_id"] == case["case_id"] and uint(trial["pid"], "pid") > 0
                and uint(trial["cpu_ns"], "CPU") == ns > 0 and receipts[path + "stderr"] == digest(b"")
                and trial["stdout_sha256"] == case["stdout_sha256"] == receipts[path + "stdout"],
                "different contest native receipt")
        result[case["case_id"]].append(ns)
    return result


def references():
    prior = prior_inputs()
    rows, hosts, seen = [], set(), set()
    for panel, pins in STUDIES.items():
        path = ("contest_accuracy" if panel == "contest-deadlines" else panel.replace("-", "_")) + "/plan.json"
        records = [collection(panel, i) for i in range(len(pins))]
        sources = records[0][1]["input_sources_sha256"]
        plan_hash = sources["experiments/" + path]
        plan = model.decode_report(registered(path, plan_hash))
        require(plan["native_rounds"] == (9 if len(pins) == 1 else 11), "different native rounds")
        boots = []
        for base, record in records:
            host = record["platform"]
            require(host["cpu_platform"] == "AMD Milan" and host["machine_type"] == "n2d-standard-4"
                    and host["threads_per_core"] == 1 and host["creation"] not in hosts
                    and record["input_sources_sha256"] == sources, "different or repeated contest acquisition")
            hosts.add(host["creation"])
            boots.append(samples(plan, plan_hash, files(base, record)))
        cpp = {Path(p).stem: (p.removeprefix("experiments/"), sha)
               for p, sha in sources.items() if p.endswith(".cpp")}
        for c in plan["cases"]:
            key = c["stdin_sha256"]
            if c["split"] != "holdout" or c["cohort"] != "prospective" or key in prior:
                continue
            require(key not in seen, "duplicate prospective contest input")
            seen.add(key)
            name, problem = c["case_id"], c["program"]
            source, sha = cpp[problem]
            row = dict(case=name, problem=problem, panel=panel, language="CPP20", source=source, source_sha256=sha,
                       binary_sha256=c["binary_sha256"], input_sha256=key, expected_sha256=c["stdout_sha256"],
                       gce_samples_ns=boots[0][name])
            if len(boots) == 2:
                row.update(peer_panel=panel + "-repeat", peer_samples_ns=boots[1][name])
            rows.append(row)
    require(model.fingerprint(rows) == REFERENCE, "different contest holdout registrations")
    return rows


def inputs(rows, args):
    """Use the registered stdin bytes from the original run, without generating or running an oracle."""
    require(model.fingerprint(rows) == REFERENCE, "different contest holdout")
    flags = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        binaries = {}
        for panel, group in groupby(rows, key=lambda r: r["panel"]):
            payload = files(*collection(panel, 0), inputs_only=True)
            for row in group:
                program = row["problem"]
                if program not in binaries:
                    src, binary = Path(tmp) / (program + ".cpp"), Path(tmp) / program
                    src.write_bytes(registered(row["source"], row["source_sha256"]))
                    subprocess.run(["g++", *flags, "-std=c++20", "-O2", "-static", "-s", "-march=x86-64-v2",
                                    "-Wl,--build-id=none", src, "-o", binary], check=True)
                    binaries[program] = binary.read_bytes()
                key = row["input_sha256"]
                yield row, verified(binaries[program], row["binary_sha256"]), verified(payload["inputs/" + key], key)
