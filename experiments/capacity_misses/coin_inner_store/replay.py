"""Replay the ordinary compiler control, relative-clock verdicts and store-placement predictions."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
CAP = HERE.parent
graph = runpy.run_path(str(CAP / "graph_stage_cost/graph_evidence.py"))
require, sha = graph["require"], graph["sha"]
prepare = runpy.run_path(str(HERE / "prepare.py"))
FREEZE = "2b7e62dc2e42bc12b22b8331a2c45c38de3581b8"
REGISTRATION = "897fabe91f9dea722cbe0ca82bc35f04d75b0e92ceb24fa75c38a64197d8c8c4"
PHASES = ("primary", "repeat")


def read(path):
    return json.loads(path.read_bytes())


def registered():
    reg = read(HERE / "registration.json")
    plan = read(HERE / "frozen.json")
    proto = plan["protocol"]
    old = read(CAP / "coin_scale/registration.json")["payload"]
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "frozen.json").read_bytes()) == reg["payload"]["plan.json"] and
            proto == read(HERE / "protocol.json") and
            plan["source_sha256"] == sha((HERE / "accumulator.cpp").read_bytes()), "different frozen sources")
    for name, digest in reg["payload"].items():
        if name.startswith("dynamorio/") or name in ("probe.so", "guest.py", "guest.sh"):
            require(digest == old[name], "different registered runtime")
    cases = {}
    for target in proto["targets"]:
        for base in proto["bases"]:
            label = f"n{target}-b{base}"
            data, answer = prepare["case_data"](target, base)
            stdin = "inputs/" + label
            require(sha(data) == reg["payload"][stdin], "different input")
            for solver in proto["solvers"]:
                name = solver + "-" + label
                elf = reg["payload"]["bin/" + name]
                original = old.get("bin/" + solver + "-beyond", reg["payload"]["bin/accumulator-n524309-b3"])
                require(elf == original, "different solver")
                cases[name] = dict(stdin=stdin, stdin_sha256=sha(data), expected_sha256=sha(answer), elf_sha256=elf)
    require(cases == plan["cases"] and plan["client_sha256"] == old["probe.so"], "different workload")
    return reg, plan


def verify_assembly(archive, reg):
    require(sha(archive.read_bytes()) == reg["archive_sha256"], "unexpected workload archive")
    # Use the submitted stripped ELFs. The indicated backedges delimit the denomination/amount loop.
    instructions = {
        "amount-first": {0x403ddd: "mov ecx,DWORD PTR [rdi]", 0x403de8: "cmovg edx,ecx",
                         0x403deb: "mov DWORD PTR [rdi],edx", 0x403df4: "jne 0x403dd0"},
        "accumulator": {0x403ddf: "mov edx,DWORD PTR [rdi+rdx*4]", 0x403de7: "cmovg ecx,edx",
                        0x403df1: "jne 0x403dd0", 0x403df3: "mov DWORD PTR [rdi+rsi*4],ecx"},
        "coin-first": {0x403df3: "mov ecx,DWORD PTR [rax]", 0x403dfd: "add rax,0x4",
                       0x403e01: "mov DWORD PTR [rax-0x4],edx", 0x403e07: "jne 0x403df0"}}
    with tempfile.TemporaryDirectory() as temporary, tarfile.open(archive) as tar:
        for solver, expected in instructions.items():
            name = "bin/" + solver + "-n524309-b3"
            elf = Path(temporary) / solver
            elf.write_bytes(tar.extractfile(name).read())
            require(sha(elf.read_bytes()) == reg["payload"][name], "unexpected executable")
            dis = subprocess.check_output(["objdump", "-d", "-M", "intel", "--no-show-raw-insn",
                                           "--start-address=0x403dd0", "--stop-address=0x403e0b", elf], text=True)
            found = {}
            for line in dis.splitlines():
                address, sep, asm = line.strip().partition(":")
                if sep and address.isalnum() and int(address, 16) in expected:
                    found[int(address, 16)] = " ".join(asm.partition("<")[0].split())
            require(found == expected, "unexpected hot loop: " + solver)


def v13_ns(counters):
    n = (counters["instructions"] + counters["rep_bytes"]) * 1139371945900000
    return -(-n // 4752214584908649)


def compare_limit(candidate, reference, work_ratio, factor):
    ac = [Fraction(x, r) <= factor for x in candidate for r in reference]
    if any(ac) != all(ac):
        return "native_mixed"
    if (work_ratio <= factor) == all(ac):
        return "correct_ac" if all(ac) else "correct_tle"
    return "false_ac" if work_ratio <= factor else "false_tle"


def analyze(proto, samples):
    comparisons = {}
    counts = {solver: Counter() for solver in proto["solvers"][1:]}
    for target in proto["targets"]:
        for base in proto["bases"]:
            label = f"n{target}-b{base}"
            m = {s: samples[s + "-" + label] for s in proto["solvers"]}
            ref, old, new = [m[s] for s in proto["solvers"]]
            ref_time, old_time, new_time = [median(s["native_us"]) for s in (ref, old, new)]
            native_speedup = Fraction(old_time, new_time)
            work_speedup = Fraction(old["clock_ns"], new["clock_ns"])
            closure = Fraction(old_time - new_time, old_time - ref_time) if old_time > ref_time else None
            updates = sum(max(0, target + 1 - base ** k) for k in range(6))
            alternatives = {}
            for solver in proto["solvers"][1:]:
                alt = m[solver]
                native_ratio = Fraction(median(alt["native_us"]), ref_time)
                score_ratio = Fraction(alt["clock_ns"], ref["clock_ns"])
                verdicts = {f: compare_limit(alt["native_us"], ref["native_us"], score_ratio, Fraction(f))
                            for f in proto["limit_factors"]}
                counts[solver].update(verdicts.values())
                alternatives[solver] = dict(native_ratio=str(native_ratio), work_ratio=str(score_ratio),
                                            relative_error=str(score_ratio / native_ratio - 1), verdicts=verdicts)
            comparisons[label] = dict(amount_inner_stores=updates, accumulator_inner_stores=0,
                                      accumulator_outer_stores=target, removed_stores=updates - target,
                                      native_speedup=str(native_speedup), work_speedup=str(work_speedup),
                                      closes_fraction=str(closure) if closure is not None else None,
                                      faster=new_time < old_time, exceeds_work_speedup=native_speedup > work_speedup,
                                      closes_half=closure is not None and closure > Fraction(1, 2),
                                      alternatives=alternatives)
    passed = (all(v["faster"] and v["exceeds_work_speedup"] for v in comparisons.values()) and
              sum(v["closes_half"] for v in comparisons.values()) >= 4)
    return dict(cases=comparisons, verdicts=counts, matches_prediction=passed)


def replay(payload=None):
    reg, plan = registered()
    if payload:
        verify_assembly(payload, reg)
    hosts = read(HERE / "evidence/cloud.json")
    require(set(hosts) == set(PHASES) and all(hosts["primary"][key] != hosts["repeat"][key]
            for key in ("instance_id", "boot_disk_id", "boot_sha256")), "reused guest")
    out = {}
    for phase in PHASES:
        runs, steal = graph["read_boot"](phase, hosts[phase], reg, plan, evidence=HERE / "evidence", freeze=FREEZE)
        samples = {}
        for name, arms in runs.items():
            features = [row["counters"] for row in arms["rep"]]
            require(all(f == features[0] for f in features), "unstable counters")
            samples[name] = dict(native_us=[r["cpu_us"] for r in arms["native"]],
                                 instrumented_us=[r["cpu_us"] for r in arms["rep"]],
                                 counters=features[0], clock_ns=v13_ns(features[0]))
        out[phase] = dict(samples=samples, steal_ticks=steal, **analyze(plan["protocol"], samples))
    require(all(v["counters"] == out["repeat"]["samples"][k]["counters"] for k, v in
                out["primary"]["samples"].items()), "cross-boot counters differ")
    return dict(boots=out, both_match=all(b["matches_prediction"] for b in out.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--payload", type=Path, help="check the hot loops of the original submitted binaries with objdump")
    args = cli.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published results differ")
        print("Verified 324 CPU-pinned trials, six matched input comparisons on each boot, and all relative verdicts.")
    else:
        print(json.dumps(result, indent=2))
