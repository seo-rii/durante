"""Two new inputs for known Rice Hub and Money for Nothing solutions.

The four exact executables and both inputs are in Aonohako's registration.
Only ordinary Milan worker receipts supply labels. The original contest
study and the cloud calibration results are not timing references here.
"""
import base64
import gzip
from io import BytesIO
import json
from statistics import median
import tarfile

from . import component_holdout, default_model as model, divide_controls, paired_limits, revision, rome
from .archive_panel import git, verified
from .component_holdout import comparisons as comparisons
from collect import require, uint

ARCHIVE = model.HERE / "named-inputs.json.gz"
REFERENCE = "f0255a882c1b50e32e0e9bd71a54b35ba24b33a9954cc4000bc8a49ee1dfe864"
AONOHAKO = "ae1322612ad40fa664bdf4edc35f8c041a68d5e7"
ROOT = "docs/durante/component-named-native/"
REGISTRATION = "865e2ab4bb9066b785c3ee6160ed1d868d1b970a6c255fbd2cfcfd63b1624b25"
INDEX = "9921287183e06137c81e4425cfa6101821c421ecffa2041d351a27baab3b2dd5"


def contents(data, cases):
    wanted = {case[key + "_sha256"] for case in cases.values() for key in ("program", "binary", "input", "expected")}
    files = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as bundle:
        for member in bundle:
            sha = member.name.removeprefix("content/")
            require(member.isfile() and member.name == "content/" + sha and sha in wanted and sha not in files,
                    "unexpected archive member")
            files[sha] = verified(bundle.extractfile(member).read(), sha)
    require(files.keys() == wanted, "missing registered content")
    return files


def packets(reg, data):
    files = contents(data, reg["cases"])
    artifacts, recovered = {}, {}
    for name in reg["case_order"]:
        spec = reg["cases"][name]
        binary, stdin, answer = (files[spec[k + "_sha256"]] for k in ("binary", "input", "expected"))
        require(binary.startswith(b"\x7fELF\x02\x01\x01") and binary[18:20] == b"\x3e\x00"
                and spec["entry_point"] == "Main", "wrong native executable")
        artifacts[name] = [dict(name="Main", data_b64=base64.b64encode(binary).decode())]
        # The GCE requests used the raw watchdog, independent of the SDK's limit.
        body = dict(lang=spec["language"], problem_id="component-live-" + name, entry_point="Main",
                    stdin=stdin.decode(), binaries=artifacts[name], emit_logs=True, expected_stdout=answer.decode(),
                    capture_limits=dict(stdout_bytes=reg["stdout_capture_bytes"]),
                    limits=dict(time_ms=reg["raw_watchdog_ms"], memory_mb=reg["memory_mb"],
                                wall_time_ms=reg["wall_time_ms"], output_bytes=reg["stdout_execution_bytes"]))
        require(model.fingerprint(body) == spec["raw_request_sha256"], "changed native request")
        _, problem, variant = name.split("-", 2)
        row = dict(case=name, panel="component-named-native", problem=problem, variant=variant.replace("-", "_"),
                   language=spec["language"], source_sha256=spec["program_sha256"], binary_sha256=spec["binary_sha256"],
                   input_sha256=spec["input_sha256"], expected_sha256=spec["expected_sha256"],
                   request_sha256=spec["raw_request_sha256"], gce_samples_ns=[])
        recovered[name] = (row, binary, stdin, len(answer))
    verified((json.dumps(artifacts, sort_keys=True) + "\n").encode(), reg["artifacts_sha256"])
    return recovered


def samples(recovered, binding, raw, watchdog_ms):
    order = list(recovered)
    for i, (name, line) in enumerate(zip(order * 7, raw.splitlines(), strict=True)):
        row, _, _, length = recovered[name]
        expected = dict(binding, case=name, ordinal=i + 1, rep=i // len(order) + 1,
                        artifacts={"Main": row["binary_sha256"]}, binary_sha256=row["binary_sha256"],
                        input_sha256=row["input_sha256"], request_sha256=row["request_sha256"],
                        stdout_sha256=row["expected_sha256"], stdout_bytes=length)
        trial = model.decode_report(line)
        ns = component_holdout.receipt(trial, expected)
        require(uint(trial["accounting"]["process_clock_peak_ns"], "poll") < ns <= watchdog_ms * 1_000_000,
                "inconsistent native CPU")
        row["gce_samples_ns"].append(ns)


def recover(sources):
    def pinned(name, sha):
        return verified(git(sources, ROOT + name, AONOHAKO), sha)

    reg = model.decode_report(pinned("registration.json", REGISTRATION))
    index = model.decode_report(pinned("evidence/sha256.json", INDEX))

    def read(name):
        return pinned("evidence/gce/" + name, index["gce/" + name])

    audit = model.decode_report(read("audit.json"))
    hashes = audit["receipts_sha256"]
    host, identity, summary = (model.decode_report(verified(read(k), hashes[k]))
                               for k in ("platform.json", "identity.json", "summary.json"))
    kernel, worker = identity["kernel"], identity["worker"]
    binding = dict(registration_sha256=REGISTRATION, freeze=host["source"], boot_id=kernel["boot_id"],
                   server_sha256=reg["server_sha256"], runtime_bundle_sha256=reg["runtime_bundle_sha256"],
                   artifacts_sha256=reg["artifacts_sha256"])
    require(host["cpu_platform"] == "AMD Milan" and host["machine_type"] == "n2d-standard-4"
            and host["threads_per_core"] == 1 and kernel["models"] == ["AMD EPYC 7B13"]
            and kernel["affinity"] == worker["affinity"] == [1] and kernel["cpu1_thread_siblings"] == "1"
            and host["registration_sha256"] == REGISTRATION and identity["runtime"] == "ordinary"
            and host["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and identity["guest_sha256"] == reg["gce_gce_guest_py_sha256"]
            and identity["raw_watchdog_ms"] == reg["raw_watchdog_ms"]
            and all(obj[k] == v for obj in (identity, summary, audit) for k, v in binding.items())
            and summary["worker_nonce"] == audit["worker_nonce"] == worker["worker_nonce"]
            and audit["input_hashes"]["targets.tar.gz"] == reg["targets_sha256"]
            and len(reg["case_order"]) == len(set(reg["case_order"])) == audit["qualifying_cases"] == 4
            and summary["completed"] == audit["rows"] == 28 and summary["failed"] == 0
            and reg["gce_repeats"] == 7, "different Milan acquisition")
    recovered = packets(reg, pinned("targets.tar.gz", reg["targets_sha256"]))
    raw = verified(gzip.decompress(read("trials.jsonl.gz")), hashes["trials.jsonl"])
    samples(recovered, dict(binding, worker_nonce=worker["worker_nonce"]), raw, reg["raw_watchdog_ms"])
    require(all(median(row["gce_samples_ns"]) == audit["medians"][name]["cpu_ns"]
                for name, (row, *_) in recovered.items()), "different native medians")
    return [packet[:3] for packet in recovered.values()]


def prior_inputs():
    seen = {stdin for _, stdin in component_holdout.prior_pairs()}
    for panel in (component_holdout, divide_controls, paired_limits):
        rows = revision.read(panel.ARCHIVE)["reference"]
        require(model.fingerprint(rows) == panel.REFERENCE, "changed prior references")
        seen.update(r["input_sha256"] for r in rows)
    rows = revision.read(rome.ARCHIVE)["rows"]
    rome.check_reference(rows)
    return seen.union(r["input_sha256"] for r in rows)


def references(sources):
    rows = [row for row, _, _ in recover(sources)]
    digests = {r["input_sha256"] for r in rows}
    require(len(digests) == 2 and digests.isdisjoint(prior_inputs()), "reused named input")
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "changed named registration")
    for row, (original, binary, stdin) in zip(rows, recover(args.sources), strict=True):
        require(row == original, "different named request")
        yield row, binary, stdin
