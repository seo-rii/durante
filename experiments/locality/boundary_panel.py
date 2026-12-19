"""Compare one paired v14/v15 capture per solver input with two native limits.

All six held_out fast requests from the pinned v13 transfer are included.
Their native workers were the uninstrumented v12 arm. Both deadlines came
from earlier native measurements of those same inputs.
Use setarch -R and a trusted local payload. Verification executes no solvers.
"""
import argparse
import ast
import base64
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import tempfile

from . import default_model, independent as paired
from .archive_panel import check, digest, exclusions, git, verified

STUDY = "docs/durante/gce-v13-judge-transfer/"
PILOT = "docs/durante/gce-qualified-judge/"
REGISTRATION = "a859f51ea83b5e417161b92755d06235b2841d6ded267203517f35d98fb2071b"
PROBLEMS = ("range_min", "shortest_paths", "inversions")
FILES = {
    "primary": ("c860b4e06e50f87988ebaf2c508ba3b47fffd681f13e63dd10d39ca3aa18ff8b",
                "e4d1cb91a98f765ff568669e182952fe249e5b34195218604a3adb60384de4ac"),
    "repeat": ("db69e1b57fc67b516671bfec18c1808e22ed00887f29a7d472b699b62ac16393",
               "cb43c2695d3ea24bd9ffdf3adfee76f04ddfe077c9b1df739a1978097ac77632"),
}
PANEL = "judge-transfer"
IDENTITY = ("panel", "case", "problem", "language", "source_sha256", "binary_sha256",
            "input_sha256", "expected_sha256", "limits")
PRIOR105 = "b0ce7c82c4485d66d491a5ae1b2736fa9464fa40580a65566b6522cc1ebd878f"
# Ordered registrations, nominal native limits and six unfiltered receipts per limit.
REFERENCE = "e335b3e3f6da459d03c05755d4460cae4816a9f1d0b76e468d189bd5c7eaa47f"


def nominal_options(raw):
    # Preserve the insertion order of the archived HTTP request. Parse the
    # registered literal and bit shift, without importing the historical worker.
    assignment, = [n for n in ast.parse(raw).body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "NOMINAL" for t in n.targets)]
    options = {}
    for key, value in zip(assignment.value.keys, assignment.value.values):
        if isinstance(value, ast.BinOp) and isinstance(value.op, ast.LShift):
            number = ast.literal_eval(value.left) << ast.literal_eval(value.right)
        else:
            number = ast.literal_eval(value)
        options[ast.literal_eval(key)] = number
    return options


def registrations(aonohako, payload):
    registry = json.loads(verified(git(aonohako, STUDY + "registration.json"), REGISTRATION))
    plan = registry["plan"]

    def member(name):
        return verified((payload / name).read_bytes(), registry["payload"][name])

    check(json.loads(member("plan.json")) == plan, "different plan")
    raw = verified(member("case_manifest.json"), plan["cases_sha256"])
    cases = json.loads(raw)
    freeze = json.loads(verified(member("freeze.json"), plan["freeze_sha256"]))
    check(freeze["case_manifest_sha256"] == digest(raw), "different case manifest")
    pilot = json.loads(verified(git(aonohako, PILOT + "registration.json"), cases["registration_sha256"]))
    verified(git(aonohako, PILOT + "corpus.py"), cases["corpus_sha256"])
    check(json.loads(member("pilot/corpus/manifest.json")) == pilot["corpus"], "different corpus")
    options = nominal_options(member("pilot/v12_guest.py"))
    return registry, member, cases["cases"], freeze, pilot["corpus"], options


def requests(plan, options, item, binary, name, deadlines):
    artifact = {"name": "Main", "mode": "exec", "data_b64": base64.b64encode(binary).decode()}
    limits = []
    for label, limit in deadlines:
        check(type(limit) is int and limit > 0, "invalid limit")
        cell = name + "-" + label
        body = dict(problem_id=item["problem"], lang="CPP20", binaries=[artifact],
                    stdin=item["stdin"], expected_stdout=item["expected_stdout"],
                    limits={**options, "time_ms": limit}, emit_logs=True)
        request = digest(json.dumps(body).encode())
        check(request == plan["request_hashes"]["v12/native/" + cell], "unregistered native request")
        limits.append(dict(cell=cell, boundary=label, limit_ms=limit, request_sha256=request, trials=[]))
    return limits


def registered(aonohako, payload):
    registry, member, cases, freeze, corpus, options = registrations(aonohako, payload)
    cases = [r for r in cases if r["split"] == "held_out" and r["role"] == "fast"]
    check(Counter(r["problem"] for r in cases) == dict.fromkeys(PROBLEMS, 2), "incomplete cohort")
    selected = []
    for problem in PROBLEMS:
        source = digest(git(aonohako, PILOT + "corpus/" + problem + ".cpp"))
        filename = "pilot/corpus/" + problem + "-fast"
        binary = verified(member(filename), corpus[problem]["elf_sha256"]["fast"])
        for item in cases:
            if item["problem"] != problem:
                continue
            name = item["case_id"]
            stdin = verified(item["stdin"].encode(), item["stdin_sha256"])
            check(digest(binary) == item["binary_sha256"]
                  and digest(item["expected_stdout"].encode()) == item["stdout_sha256"]
                  == item["solver_stdout_sha256"], "different request payload")
            frozen = freeze["deadlines"][name]
            # Reproduce refit/freeze.py using the earlier five-run median.
            center = frozen["native_median_ns"]
            deadlines = (("low", max(1, 4 * center // 5_000_000)), ("high", -(-6 * center // 5_000_000)))
            check(all(limit == frozen[label + "_ms"] for label, limit in deadlines), "different limit")
            limits = requests(registry["plan"], options, item, binary, name, deadlines)
            spec = dict(panel=PANEL, case=name, problem=problem, language="CPP20", source_sha256=source,
                        binary_sha256=item["binary_sha256"], input_sha256=item["stdin_sha256"],
                        expected_sha256=item["stdout_sha256"], limits=limits)
            selected.append((spec, binary, stdin))
    specs = [r for r, _, _ in selected]
    check([r["case"] for r in specs] == [c["case_id"] for c in cases]
          and len({r["input_sha256"] for r in specs}) == 6
          and len({r["binary_sha256"] for r in specs}) == 3, "incomplete requests")
    attach_trials(aonohako, registry, specs)
    return selected


def attach_trials(aonohako, registry, specs, *, include_cpu=False):
    cells = {cell["cell"]: (r["binary_sha256"], cell) for r in specs for cell in r["limits"]}
    check(len(cells) == sum(len(r["limits"]) for r in specs), "duplicate request")
    arm = registry["plan"]["arms"]["v12"]
    boots = set()
    for phase, (platform_sha, trials_sha) in FILES.items():
        root = STUDY + "evidence/" + phase + "/v12/"
        host = json.loads(verified(git(aonohako, root + "platform.json"), platform_sha))
        check(host["phase"] == phase and host["arm"] == "v12" and host["affinity"] == [1]
              and host["cpuset"] == host["siblings"] == "1"
              and host["plan_sha256"] == registry["payload"]["plan.json"]
              and all(host[k] == arm[k] for k in ("engine", "binding", "image")), "incompatible host")
        boots.add(host["boot_sha256"])
        raw = verified(git(aonohako, root + "trials.jsonl.gz"), trials_sha)
        # pilot.packed wrote compact JSON. Skip unrelated cells and instrumented arms.
        tags = [b'"cell":' + json.dumps(k).encode() for k in cells]
        seen = set()
        for line in gzip.decompress(raw).splitlines():
            if b'"kind":"native"' not in line or not any(tag in line for tag in tags):
                continue
            row = json.loads(line)
            name, rep = row["cell"], row["rep"]
            binary, cell = cells[name]
            receipt = row["receipt"]
            check(row["kind"] == "native" and (name, rep) not in seen
                  and rep == len(cell["trials"]) % 3 + 1 and "cpu_accounting" in receipt
                  and not any(k.startswith("work_measurement") for k in receipt)
                  and {Path(e["path"]).name for e in row["execs"]} == {"Main", "server"}
                  and row["binary_sha256"] == binary and row["request_sha256"] == cell["request_sha256"],
                  "invalid native receipt")
            seen.add((name, rep))
            # Preserve every status and its explanation, including non-AC/TLE outcomes.
            cell["trials"].append(dict(phase=phase, boot_sha256=host["boot_sha256"], rep=rep,
                                       sequence=row["sequence"], trial_sha256=digest(line),
                                       status=receipt["status"], reason=receipt.get("reason"),
                                       verdict_source=receipt.get("verdict_source"),
                                       exit_code=receipt.get("exit_code"), stdout_sha256=digest(row["stdout"].encode())))
            if include_cpu and receipt["status"] in ("Accepted", "Wrong Answer"):
                cpu = receipt["cpu_accounting"]
                ns = receipt["cpu_time_ns"]
                check(receipt.get("exit_code") == 0 and receipt["verdict_source"] == "stdout"
                      and cpu["selected_source"] == "wait_rusage" and type(ns) is int and ns > 0
                      and ns == cpu["wait_target_ns"]
                      == cpu["wait_user_ns"] + cpu["wait_system_ns"] - cpu["rusage_baseline_ns"],
                      "different completed native CPU receipt")
                cell["trials"][-1]["cpu_ns"] = ns
        check(seen == {(k, rep) for k in cells for rep in (1, 2, 3)}, "incomplete native receipts")
    check(len(boots) == 2, "reused boot")


def reference(rows):
    return default_model.fingerprint([{k: r[k] for k in IDENTITY} for r in rows])


def disjoint(rows, independent, existing):
    prior = exclusions(Path(existing))
    # The prior panel contributes only identifiers, never measurements or outcomes.
    with Path(independent).open() as stream:
        next(stream)
        ids = [[row[k] for k in prior] for row in map(json.loads, stream)]
    verified(json.dumps(sorted(ids), separators=(",", ":")).encode(), PRIOR105)
    for key, values in zip(prior, zip(*ids)):
        prior[key].update(values)
    check(all(r[k] not in used for k, used in prior.items() for r in rows), "overlap with earlier panel")


def contract():
    return dict(paired.contract(), panels=[PANEL], reference_sha256=REFERENCE)


def validate(meta, rows, independent, *, existing=default_model.HERE):
    paired.validate_pairs(meta, rows, contract(), IDENTITY)
    check(reference(rows) == REFERENCE, "changed requests, limits or receipts")
    disjoint(rows, independent, existing)
    return meta, rows


def load(path, independent, *, existing=default_model.HERE):
    """Return the six pairs with two limits and six native outcomes per limit."""
    return validate(*paired.read_pairs(path), independent, existing=existing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("aonohako", "payload"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--existing", type=Path, default=default_model.HERE)
    parser.add_argument("--verify-only", action="store_true")
    for key in ("independent", "output", "client", "v14", "drrun"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    selected = registered(args.aonohako, args.payload)
    specs = [r for r, _, _ in selected]
    check(reference(specs) == REFERENCE, "changed original registration")
    if args.verify_only:
        print(REFERENCE)
        return
    if not all((args.independent, args.output, args.client, args.v14, args.drrun)):
        parser.error("supply --independent --output --client --v14 --drrun")
    if args.output.exists() or args.cpu not in os.sched_getaffinity(0) or args.timeout <= 0:
        parser.error("use a new output path, available CPU and positive timeout")
    disjoint(specs, args.independent, args.existing)
    with tempfile.TemporaryDirectory() as tmp:
        meta, rows = paired.measure_pairs(args, Path(tmp), selected, contract())
        validate(meta, rows, args.independent, existing=args.existing)
        paired.save(args.output, meta, rows)


if __name__ == "__main__":
    main()
