"""Check one ordinary estimate per ELF/input against 109 native judge requests.

Use both original guest payload tarballs with --verify-only or --capture.
The checked observation archive replays without those tarballs or Aonohako.
These are fresh binaries and inputs. Several algorithms overlap development.
"""
import argparse
import base64
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile

from . import benchmark, contest, default_model as model, independent, revision, validation
from .archive_panel import check, digest, git, verified
from collect import uint


ARCHIVE = model.HERE / "transfer-limits.json.gz"
SHARED, DC = "shared-three-problems", "dynamic-connectivity"
# Each registration pins the payload, plan, binaries and HTTP request digests.
# The infrastructure record pins the raw journals from both boots.
PINS = {
    SHARED: ("0199b4e5fe19d18258383863a1b14630876464d9c72ab8d910fa9bb52077e962",
             "088bd0814c1233b80ef7e9aea7fd700473fe0f74d928ae9b3b11321c9e67ec6e"),
    DC: ("bbb722b2210034532ff463e6b31ad41ae08ca65784660220f3851244a45f0374",
         "46212d9351b1a5d7722965e4ecf007a10b0531764374e54c4f21df878b5edc50"),
}
PRIOR = "0ef0ffd6b2be27ae6da2985d5486c3d54c72b411e1470d88e0a9f737652ae34b"
REFERENCE = "c9139b25b552eb7ed0cb401d9f8c1ec525b65ea92774cd5db2ef7e6a2732f142"


def request(plan, cell, binary):
    # Reproduce the insertion order in the original guest's json.dumps.
    key, _, ms, mode = cell
    p, item = plan["protocol"], plan["inputs"][key]
    problem = (plan["problem_ids"][key] if mode in ("correct", "wrong", "off-limit")
               else plan["control_problem_ids"][mode])
    oracle = p["wrong_expected_stdout"] if mode == "wrong" else item["expected_stdout"]
    artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
    body = dict(problem_id=problem, lang="CPP20", binaries=[artifact], stdin=item["stdin"],
                expected_stdout=oracle, emit_logs=True, limits=dict(
                    time_ms=ms, wall_time_ms=p["nominal_wall_ms"], memory_mb=p["nominal_memory_mb"],
                    output_bytes=p["output_bytes"]))
    return digest(json.dumps(body).encode()), digest(oracle.encode())


def receipt(row, trace, output, panel):
    # A native control ran server -> Main directly, once, on CPU 1.
    calls = []
    for line in trace:
        match = re.search(r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", line)
        check(match, "malformed exec trace")
        cpu, path, pid = match.groups()
        if Path(path).name in ("server", "Main", "drrun", "libdynamorio.so"):
            calls.append((int(cpu), Path(path).name, pid))
    result, stdout = row["result"], row["stdout"]
    check(len(calls) == 2 and calls == [(1, "server", calls[0][2]), (1, "Main", calls[0][2])]
          and not any(k.startswith("work_measurement") for k in result), "unexpected measured run")
    cpu, ns = result["cpu_accounting"], result["cpu_time_ns"]
    check(cpu["selected_source"] == "wait_rusage" and uint(ns, "native CPU") > 0
          and ns == cpu["wait_target_ns"] == cpu["wait_user_ns"] + cpu["wait_system_ns"] - cpu["rusage_baseline_ns"],
          "inconsistent native CPU")
    status, source = result["status"], result["verdict_source"]
    if status == contest.TLE:
        check(source in ("cpu_time", "cpu_time_final")
              and (output.startswith(stdout) if panel == DC else stdout in ("", output)),
              "invalid native timeout")
    else:
        expected = contest.WA if row["cell"][3] == "wrong" else contest.AC
        check(status == expected and source == "stdout" and result["exit_code"] == 0 and stdout == output,
              "inconsistent native output")
    return dict(status=status, verdict_source=source, stdout_sha256=digest(stdout.encode()), cpu_ns=ns)


def attach_trials(aonohako, root, panel, registration, plan, limits):
    hosts = json.loads(verified(git(aonohako, root + "evidence/infrastructure.json"), PINS[panel][1]))
    check(set(hosts) == {"primary", "repeat"} and len({h["boot_sha256"] for h in hosts.values()}) == 2,
          "expected two boots")
    for phase in ("primary", "repeat"):
        host = hosts[phase]
        raw = verified(git(aonohako, root + f"evidence/{phase}.tar.gz"), host["raw_sha256"])
        with tarfile.open(fileobj=BytesIO(raw)) as src:
            guest = json.load(src.extractfile("output/platform.json"))
            records = src.extractfile("output/trials.jsonl").read().splitlines()
            traces = src.extractfile("output/exec-trace.txt").read().splitlines()
        check(host["exit"] == 0 and host["archive_sha256"] == registration["archive_sha256"]
              and host["platform"]["cpu_platform"] == "AMD Milan" and host["platform"]["threads_per_core"] == 1
              and guest["boot_sha256"] == host["boot_sha256"] and guest["phase"] == phase
              and guest["affinity"] == [1] and guest["cpuset"] == guest["siblings"] == "1"
              and guest["plan_sha256"] == registration["payload"]["plan.json"]
              and guest["controller_sha256"] == registration["payload"]["controller"]
              and len(records) == registration["expected_rows"]["."], "different native experiment")
        for i, (line, raw_trace) in enumerate(zip(records, traces, strict=True)):
            row = json.loads(line)
            cell = tuple(row["cell"])
            if row["arm"] != "native" or cell not in limits:
                continue
            index, events = json.loads(raw_trace)
            check(index == row["index"] == i and row["request_sha256"] == limits[cell]["request_sha256"],
                  "wrong native request")
            trial = receipt(row, events, plan["inputs"][cell[0]]["expected_stdout"], panel)
            limits[cell]["trials"].append(dict(trial, phase=phase, rep=row["rep"], trial_sha256=digest(line)))
    for item in limits.values():
        check([(t["phase"], t["rep"]) for t in item["trials"]] ==
              [(p, r) for p in ("primary", "repeat") for r in range(3)], "missing or reordered trial")


def panel_inputs(aonohako, panel, payload, *, with_oracle=False):
    root = f"docs/durante/gce-v13-{panel}/"
    reg = json.loads(verified(git(aonohako, root + "registration.json"), PINS[panel][0]))
    raw = verified(payload.read_bytes(), reg["archive_sha256"])
    with tarfile.open(fileobj=BytesIO(raw)) as src:
        files = {name: verified(src.extractfile(name).read(), pin) for name, pin in reg["payload"].items()
                 if name == "plan.json" or name.startswith("bin/")}
    plan = json.loads(files["plan.json"])
    inputs, limits = {}, {}
    for cell in plan["protocol"]["cells"]:
        key, solver, ms, mode = cell
        # The second experiment also repeated older panels and successor
        # controls. Include only the new dynamic connectivity inputs.
        if panel == DC and key not in plan["dc_keys"]:
            continue
        binary = verified(files["bin/" + solver], plan["binaries"][solver])
        request_hash, oracle = request(plan, cell, binary)
        check(request_hash == reg["request_sha256"][json.dumps(cell, separators=(",", ":"))]
              and tuple(cell) not in limits, "unregistered or duplicate request")
        if (key, solver) not in inputs:
            item = plan["inputs"][key]
            stdin = item["stdin"].encode()
            source = plan["sources"]["solvers/" + solver + ".cpp"] if panel == DC else None
            # The "wrong" requests change the judge's expected answer.
            # Even an always-timed-out solver must produce the true answer here.
            answer = item["expected_stdout"].encode()
            spec = dict(panel=panel, case=f"{key}-{solver}", problem=plan["problem_ids"][key], language="CPP20",
                        binary_sha256=digest(binary), source_sha256=source, input_sha256=digest(stdin),
                        expected_sha256=digest(answer), limits=[])
            inputs[key, solver] = (spec, binary, stdin, answer) if with_oracle else (spec, binary, stdin)
        spec = inputs[key, solver][0]
        check((oracle != spec["expected_sha256"]) == (mode == "wrong"), "wrong output control")
        test = dict(cell=f"{key}-{solver}-{ms}-{mode}", limit_ms=ms, mode=mode, oracle_sha256=oracle,
                    request_sha256=request_hash, trials=[])
        limits[tuple(cell)] = test
        spec["limits"].append(test)
    attach_trials(aonohako, root, panel, reg, plan, limits)
    return list(inputs.values())


def disjoint(specs):
    prior = [*model.training()[1], *independent.load(validation.INPUTS)[1], *contest.read()]
    keys = ("problem", "source_sha256", "binary_sha256", "input_sha256")
    check(model.fingerprint(sorted([[r[k] for k in keys] for r in prior])) == PRIOR, "different prior cohorts")
    requests = {r.get("request_sha256") for r in prior}
    requests.update(c["request_sha256"] for r in prior for c in r.get("limits", []))
    check(all(c["request_sha256"] not in requests for r in specs for c in r["limits"]), "reused request")
    prior.extend(model.controls(model.read_model()["engine"]).values())
    for k in keys:
        check({r[k] for r in specs if r[k] is not None}.isdisjoint(r.get(k) for r in prior), "reused " + k)


def registered(aonohako, shared, dc, *, with_oracle=False):
    inputs = panel_inputs(aonohako, SHARED, shared, with_oracle=with_oracle)
    inputs.extend(panel_inputs(aonohako, DC, dc, with_oracle=with_oracle))
    specs = [packet[0] for packet in inputs]
    check(model.fingerprint(specs) == REFERENCE, "changed deadline registrations")
    disjoint(specs)
    return inputs


def contract():
    return dict(independent.contract(current=True), client=model.NEW_CLIENT, source_commit=model.NEW_SOURCE,
                panels=list(PINS), reference_sha256=REFERENCE, prior_sha256=PRIOR)


def validate(data):
    check(set(data) == {"meta", "host", "reference", "observations", "observations_sha256"}
          and model.fingerprint(data["meta"]) == model.fingerprint(contract()), "incompatible capture")
    host = data["host"]
    check(set(host) == {"cpu", "timeout", "kernel", "model"} and uint(host["cpu"], "CPU") >= 0
          and uint(host["timeout"], "timeout") > 0 and all(
              isinstance(host[k], str) and host[k] for k in ("kernel", "model")), "wrong host")
    check(model.fingerprint(data["reference"]) == REFERENCE, "changed deadline registrations")
    check(model.fingerprint(data["observations"]) == data["observations_sha256"], "changed observations")
    return revision.attach(data["reference"], data["observations"])


def capture(args, work, inputs):
    host = benchmark.overhead.host_identity(args.cpu)
    clients = {"v15": work / "libdurante.so", "v14": args.v14}
    shutil.copyfile(args.client, clients["v15"])
    os.sched_setaffinity(0, {args.cpu})
    independent.verify_installation(args, clients, revision.engine())
    check(benchmark.CLIENT == ["-rep_bytes"], "different client options")
    rows = revision.measure(args, work, clients, inputs)
    independent.verify_installation(args, clients, revision.engine())
    return dict(meta=contract(), host=dict(cpu=args.cpu, timeout=args.timeout, kernel=host["kernel"],
                                           model=host["cpu"]["model name"]),
                reference=[r for r, _, _ in inputs], observations=rows, observations_sha256=model.fingerprint(rows))


def score(rows, prices):
    cells = []
    for row, ns in zip(rows, validation.times(rows, {"ordinary": prices})["ordinary"], strict=True):
        for test in row["limits"]:
            output = contest.AC if row["expected_sha256"] == test["oracle_sha256"] else contest.WA
            prediction = contest.TLE if ns > test["limit_ms"] * 1_000_000 else output
            cells.append(dict(panel=row["panel"], cell=test["cell"], mode=test["mode"], limit_ms=test["limit_ms"],
                              predicted=prediction, predicted_ns=ns,
                              native=dict(Counter(t["status"] for t in test["trials"]))))
    return dict(all=contest.totals(cells), by_panel={p: contest.totals([c for c in cells if c["panel"] == p])
                                                    for p in PINS},
                correct_mode=contest.totals([c for c in cells if c["mode"] == "correct"]), cells=cells)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("aonohako", "shared", "dc", "drrun", "v14", "client"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=900)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if args.capture or args.verify_only:
        if not all((args.aonohako, args.shared, args.dc)):
            parser.error("supply --aonohako and both --shared and --dc payload tarballs")
        if args.capture and (args.archive.exists() or not all((args.drrun, args.v14, args.client))
                             or args.timeout <= 0 or args.cpu not in os.sched_getaffinity(0)):
            parser.error("supply a new archive, both clients, launcher, available CPU and positive timeout")
        inputs = registered(args.aonohako, args.shared, args.dc)
        if args.verify_only:
            print(REFERENCE)
            return
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args, Path(tmp), inputs)
        validate(data)
        revision.write(args.archive, data)
    rows = validate(revision.read(args.archive))
    print(json.dumps(score(rows, model.read_model()), indent=2))


if __name__ == "__main__":
    main()
