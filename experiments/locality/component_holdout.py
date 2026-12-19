"""Six new requests for known C++/Rust solutions, timed on one ordinary Milan worker.

Reconstruct the originals from Aonohako's compiler journals and the Durante
contest generator. Only the seven GCE wait4 samples per request are labels.
"""
import base64
import gzip
import json
from statistics import median
from types import ModuleType

from . import default_model as model, mixed_transfer, revision
from .archive_panel import digest, git, verified
from collect import require, uint


ARCHIVE = model.HERE / "component-holdout.json.gz"
REFERENCE = "4b7cc7a75ffbcd8bdf6fffd6067f1cb407c6206b3e8d28328dec9333389d7145"
AONOHAKO = "ae1322612ad40fa664bdf4edc35f8c041a68d5e7"
ROOT = "docs/durante/component-native-holdout/"
REGISTRATION = "f0c009b56793483e61812ce3e6bb3d9fb5091ecf6c1ff5afabd393f7153ae78f"
INDEX = "32b4df27a2be71dba541ddf9ece894f5ae7a64dd7f630bbdd546ff7b8a300749"
CORPUS = "6362c6ef6aada323044b6c6e91839e9e494ecc2f"
GENERATOR = "67e951658b61e625adedadecd83049ef3a3d5ba841a139ad191e392ea162dae3"
PRIOR = "6cf202fb4503759e058127dfd804ca2a8ce50d270c249c70ea97d242be4f3557"


def workloads(reg):
    def source(path):
        return git(model.HERE.parents[1], "tests/contest/" + path, CORPUS)

    require(reg["corpus_commit"] == CORPUS, "different contest corpus")
    corpus = ModuleType("pinned_contest_problems")
    exec(compile(verified(source("problems.py"), GENERATOR), "tests/contest/problems.py", "exec"), vars(corpus))
    cases = {}
    for problem, tier in (("dijkstra_heap", "lite"), ("dijkstra_heap", "full"), ("lcs", "full")):
        stdin = corpus.generate(problem, tier)
        stdout = corpus.reference(problem, stdin).encode()
        folder = corpus.VARIANTS.get(problem, problem)
        for family, lang, suffix in (("cpp", "CPP20", "cpp"), ("rust", "RUST2024", "rs")):
            name = f"{family}-{problem.replace('_', '-')}-{tier}"
            program = source(f"{folder}/sol.{suffix}")
            item = dict(name="Main." + suffix, data_b64=base64.b64encode(program).decode())
            request = dict(lang=lang, sources=[item], emit_logs=True)
            spec = dict(language=lang, source_name=item["name"], entry_point="Main",
                        program_sha256=digest(program), input_sha256=digest(stdin), expected_sha256=digest(stdout),
                        compile_body_sha256=model.fingerprint(request))
            require(reg["cases"][name] == spec, "different contest submission or I/O")
            cases[name] = (problem, tier, stdin, stdout, request)
    require(len(reg["case_order"]) == 6 and set(reg["case_order"]) == cases.keys(), "different case order")
    return cases


def wire(request):
    return json.dumps(request, separators=(",", ":"), ensure_ascii=False).encode()


def executable(response, files):
    raw = verified(response["response_body"].encode(), response["response_sha256"])
    terminal, = [json.loads(line[6:], object_pairs_hook=model.unique)
                 for frame in raw.replace(b"\r\n", b"\n").split(b"\n\n")
                 if b"event: result" in frame.splitlines() for line in frame.splitlines() if line.startswith(b"data: ")]
    artifact, = terminal["artifacts"]
    require(terminal["status"] == "OK" and artifact["name"] == "Main" and artifact["mode"] == "exec",
            "failed native compilation")
    binary = base64.b64decode(artifact["data_b64"], validate=True)
    require(len(binary) >= 64 and binary.startswith(b"\x7fELF\x02\x01\x01") and binary[18:20] == b"\x3e\x00"
            and files == {"Main": digest(binary)}, "different native ELF")
    return terminal["artifacts"], binary


def packets(read, reg, meta):
    cases = workloads(reg)
    artifacts, packets = {}, {}
    for family, sponsor in meta["sponsors"].items():
        journal = gzip.decompress(read(f"cloud/compiler-{family}.jsonl.gz"))
        verified(journal, meta["compiler_journal_sha256"][family])
        events = [json.loads(line, object_pairs_hook=model.unique) for line in journal.splitlines()]
        require([r["ordinal"] for r in events] == list(range(1, 7)), "different compiler journal")
        for name in (n for n in reg["case_order"] if n.startswith(family + "-")):
            problem, tier, stdin, stdout, request = cases[name]
            spec, build = reg["cases"][name], meta["cases"][name]
            i = build["compile_http_ordinal"]
            before, response, after = events[i - 2:i + 1]
            require(i in (2, 5) and build["image"] == sponsor["image"] == reg["compiler_images"][family]
                    and build["instance"] == sponsor["instance"] and build["sponsor"] == family
                    and all(r["sponsor"] == family and r["image"] == sponsor["image"] and r["slot"] == 0
                            for r in (before, response, after))
                    and all(r["path"] == "/internal/worker-instance" and r["response_status"] == 204
                            and r["response_instance"] == sponsor["instance"] for r in (before, after))
                    and response["path"] == "/compile" and response["response_status"] == 200
                    and response["request_sha256"] == digest(wire(request))
                    and response["canonical_request_sha256"] == build["compile_request_sha256"]
                    == spec["compile_body_sha256"], "different compiler or request")
            artifacts[name], binary = executable(response, build["files"])
            # Use the raw 12 s watchdog from the GCE worker's actual request.
            body = dict(lang=spec["language"], problem_id="component-live-" + name, entry_point="Main",
                        stdin=stdin.decode(), binaries=artifacts[name], emit_logs=True,
                        capture_limits=dict(stdout_bytes=reg["stdout_capture_bytes"]), expected_stdout=stdout.decode(),
                        limits=dict(time_ms=reg["raw_watchdog_ms"], memory_mb=reg["memory_mb"],
                                    wall_time_ms=reg["wall_time_ms"], output_bytes=reg["stdout_execution_bytes"]))
            require(len(wire(body)) == meta["execute_wire_bytes"][name], "different execute request size")
            row = dict(case=name, panel="component-native-holdout", problem=problem, tier=tier,
                       language=spec["language"], source_sha256=spec["program_sha256"],
                       binary_sha256=build["files"]["Main"], input_sha256=spec["input_sha256"],
                       expected_sha256=spec["expected_sha256"], request_sha256=model.fingerprint(body),
                       gce_samples_ns=[])
            packets[name] = (row, binary, stdin, len(stdout))
    verified((json.dumps(artifacts, sort_keys=True) + "\n").encode(), meta["artifacts_sha256"])
    return packets


def receipt(trial, expected):
    # The archived GCE journal contains parsed receipts and output hashes.
    require(model.exact_object({k: trial[k] for k in expected}, expected)
            and trial["mode"] == "ordinary" and trial["valid"] is True and trial["status"] == "Accepted"
            and uint(trial["exit_code"], "exit") == 0 and trial["verdict_source"] == "stdout"
            and trial["stdout_truncated"] is None and trial["stderr_truncated"] is None
            and uint(trial["stderr_bytes"], "stderr") == 0 and trial["stderr_sha256"] == digest(b""),
            "different worker, request or result")
    cpu = uint(trial["cpu_ns"], "cpu")
    audit = trial["accounting"]
    user, system, baseline = (uint(trial[k], k) for k in ("wait_user_ns", "wait_system_ns", "rusage_baseline_ns"))
    require(trial["selected_source"] == audit["selected_source"] == "wait_rusage"
            and all(uint(audit[k], k) == trial[k] for k in ("wait_user_ns", "wait_system_ns", "rusage_baseline_ns"))
            and 0 < cpu == user + system - baseline == uint(audit["wait_target_ns"], "target"), "wrong CPU time")
    return cpu


def recover(sources):
    def pinned(name, sha):
        return verified(git(sources, ROOT + name, AONOHAKO), sha)

    reg = json.loads(pinned("registration.json", REGISTRATION))
    index = json.loads(pinned("evidence/sha256.json", INDEX))

    def read(name):
        return pinned("evidence/" + name, index[name])

    audit = json.loads(read("gce/audit.json"))

    def gce(name):
        raw = read("gce/" + name + ".json")
        return json.loads(verified(raw, audit["receipts_sha256"][name + ".json"]))

    identity, host, summary = gce("identity"), gce("platform"), gce("summary")
    kernel, worker = identity["kernel"], identity["worker"]
    meta = json.loads(verified(read("cloud/compiled.json"), audit["input_hashes"]["compiled.json"]))
    binding = dict(registration_sha256=REGISTRATION, freeze=host["source"], boot_id=kernel["boot_id"],
                   server_sha256=reg["server_sha256"], runtime_bundle_sha256=reg["runtime_bundle_sha256"],
                   compile_instances={k: v["instance"] for k, v in meta["sponsors"].items()},
                   artifacts_sha256=meta["artifacts_sha256"])
    require(host["cpu_platform"] == "AMD Milan" and host["machine_type"] == "n2d-standard-4"
            and host["threads_per_core"] == 1 and kernel["models"] == ["AMD EPYC 7B13"]
            and kernel["affinity"] == worker["affinity"] == [1] and kernel["cpu1_thread_siblings"] == "1"
            and host["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and identity["runtime"] == "ordinary" and identity["raw_watchdog_ms"] == reg["raw_watchdog_ms"]
            and identity["guest_sha256"] == reg["gce_gce_guest_py_sha256"]
            and host["registration_sha256"] == meta["registration_sha256"] == REGISTRATION
            and meta["freeze"] == binding["freeze"] and meta["case_order"] == reg["case_order"]
            and all(obj[k] == v for obj in (identity, summary, audit) for k, v in binding.items())
            and summary["worker_nonce"] == audit["worker_nonce"] == worker["worker_nonce"]
            and summary["completed"] == audit["rows"] == 42 and summary["failed"] == 0
            and audit["qualifying_cases"] == 6 and reg["gce_repeats"] == 7, "different Milan acquisition")
    recovered = packets(read, reg, meta)
    raw = verified(gzip.decompress(read("gce/trials.jsonl.gz")), audit["receipts_sha256"]["trials.jsonl"])
    order = reg["case_order"]
    for i, (name, line) in enumerate(zip(order * 7, raw.splitlines(), strict=True)):
        row, _, _, length = recovered[name]
        expected = dict(binding, case=name, ordinal=i + 1, rep=i // len(order) + 1, worker_nonce=worker["worker_nonce"],
                        artifacts={"Main": row["binary_sha256"]}, compiler_instance=meta["cases"][name]["instance"],
                        request_sha256=row["request_sha256"], stdout_sha256=row["expected_sha256"], stdout_bytes=length)
        row["gce_samples_ns"].append(receipt(json.loads(line, object_pairs_hook=model.unique), expected))
    require(all(median(recovered[n][0]["gce_samples_ns"]) == audit["medians"][n]["cpu_ns"] for n in order),
            "different native medians")
    return [recovered[name][:3] for name in order]


def prior_pairs():
    prior = mixed_transfer.prior_rows()
    prior.extend(revision.read(mixed_transfer.ARCHIVE)["rows"])
    for stem in ("orders", "working-set", "contest-transfer", "division", "query-order"):
        prior.extend(revision.read(model.HERE / (stem + ".json.gz"))["reference"])
    pairs = sorted((r["binary_sha256"], r["input_sha256"]) for r in prior)
    require(model.fingerprint(pairs) == PRIOR, "changed prior registrations")
    return set(pairs)


def references(sources):
    rows = [row for row, _, _ in recover(sources)]
    require(prior_pairs().isdisjoint((r["binary_sha256"], r["input_sha256"]) for r in rows),
            "repeated solver and input")
    return rows


def inputs(rows, args):
    for row, (original, binary, stdin) in zip(rows, recover(args.sources), strict=True):
        require(row == original, "changed native request")
        yield row, binary, stdin


def comparisons(rows, estimates):
    """Compare C++ and Rust on identical inputs. Separate overlapping sample ranges."""
    groups = {}
    for row, ns in zip(rows, estimates, strict=True):
        group = groups.setdefault((row["problem"], row["input_sha256"]), {})
        require(row["language"] not in group, "duplicate implementation")
        group[row["language"]] = row["gce_samples_ns"], ns
    result = dict(pairs=len(groups), correct=0, predicted_ties=0, stable=0, stable_correct=0)
    for group in groups.values():
        require(group.keys() == {"CPP20", "RUST2024"}, "missing implementation")
        (cpp, x), (rust, y) = group["CPP20"], group["RUST2024"]
        correct = (median(cpp) - median(rust)) * (x - y) > 0
        stable = max(cpp) < min(rust) or max(rust) < min(cpp)
        result["correct"] += correct
        result["predicted_ties"] += x == y
        result["stable"] += stable
        result["stable_correct"] += stable and correct
    return result
