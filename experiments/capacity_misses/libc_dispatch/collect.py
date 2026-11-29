"""Collect ordinary native timings and read resolved glibc IFUNC slots from registered static ELFs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import subprocess
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
STUDIES = ("string_matching", "path_mwis")
SAMPLES = {"string_matching": ("random-z", "matcher.cpp"), "path_mwis": ("long-table", "mwis.cpp")}
MASK = ("-AVX,-AVX2,-AVX512F,-AVX_Fast_Unaligned_Load,-ERMS,-FSRM,-FMA,-BMI1,-BMI2,"
        "-Prefer_ERMS,-Prefer_FSRM,-AVX512VL,-AVX512BW,-AVX512DQ,-AVX512CD,-RTM,-SSE4_2_XMM")


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def schedule(plan):
    keys = [(study, group, solver) for study, groups in plan["groups"].items()
            for group, solvers in groups.items() for solver in solvers]
    rng = random.Random(plan["seed"])
    abba = ["host", "matched", "matched", "host"]
    for rep in range(plan["rounds"]):
        order = keys.copy()
        rng.shuffle(order)
        for index, key in enumerate(order):
            arms = abba if (rep + index) % 2 == 0 else ["matched", "host", "host", "matched"]
            for arm in arms:
                yield rep, key, arms, arm


def unpack(study, payload, root, retained):
    original = HERE.parent / study
    reg, plan = read(original / "registration.json"), read(original / "frozen.json")
    if digest(payload.read_bytes()) != reg["archive_sha256"] or digest((original / "frozen.json").read_bytes()) != reg["payload"]["plan.json"]:
        raise ValueError("different registered payload")
    root.mkdir()
    # Derive every extracted name from the trusted repository registration.
    with tarfile.open(payload) as archive:
        for name, expected in reg["payload"].items():
            if name != "original.so" and not name.startswith(("bin/", "inputs/", "dynamorio/")):
                continue
            entry = archive.getmember(name)
            data = archive.extractfile(entry).read()
            if not entry.isfile() or digest(data) != expected:
                raise ValueError("different registered member: " + name)
            dst = root / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            mode = 0o700 if entry.mode & 0o111 else 0o600
            if (expected, mode) in retained:
                os.link(retained[expected, mode], dst)
            else:
                dst.write_bytes(data)
                dst.chmod(mode)
                retained[expected, mode] = dst
    return plan


def symbols(exe, folder, study, checked, solver):
    original = HERE.parent / study
    src = original / SAMPLES[study][1]
    if digest(src.read_bytes()) != checked["source_sha256"][src.name]:
        raise ValueError("different source")
    flags = checked["flags"]
    stripped, unstripped = folder / "stripped", folder / "unstripped"
    for args, dst in ((flags, stripped), ([v for v in flags if v != "-s"], unstripped)):
        subprocess.run(["g++", *args, "-DSOLVER_" + solver.upper(), src, "-o", dst], check=True)
    if stripped.read_bytes() != exe.read_bytes():
        raise ValueError("local compiler did not reproduce the original ELF")
    for section in (".text", ".rodata", ".rela.plt", ".got.plt"):
        for binary, prefix in ((unstripped, "symbols"), (exe, "original")):
            dest = folder / (prefix + section)
            subprocess.run(["objcopy", "--dump-section", section + "=" + str(dest), binary, folder / "discard"], check=True)
        if (folder / ("symbols" + section)).read_bytes() != (folder / ("original" + section)).read_bytes():
            raise ValueError("symbol build differs: " + section)
    relocs = subprocess.check_output(["readelf", "-Wr", exe], text=True)
    got = {int(a, 16): int(b, 16) for a, b in re.findall(
           r"^(\w+)\s+\w+\s+R_X86_64_IRELATIVE\s+([a-f0-9]+)$", relocs, re.M)}
    if not got:
        raise ValueError("no static IFUNC slots")
    names = {}
    for line in subprocess.check_output(["nm", "-n", unstripped], text=True).splitlines():
        parts = line.split()
        if len(parts) == 3 and re.fullmatch(r"[a-fA-F0-9]+", parts[0]):
            names.setdefault(int(parts[0], 16), []).append(parts[2])
    return got, names


def dispatch(study, root, checked, output):
    case = SAMPLES[study][0]
    spec = checked["cases"][case]
    source, stdin = root / "bin" / case, (root / spec["stdin"]).read_bytes()
    with tempfile.TemporaryDirectory(dir=output) as scratch:
        directory = Path(scratch)
        # Use the same target path in all arms; ELF addresses are fixed by its static link.
        exe = directory / "Main"
        exe.write_bytes(source.read_bytes())
        exe.chmod(0o700)
        got, names = symbols(exe, directory, study, checked, case.split("-")[1])
        observations = {}
        for arm in ("native", "masked", "meter-host", "meter-v2"):
            env = {"PATH": os.defpath, "LC_ALL": "C", "DYNAMORIO_CONFIGDIR": str(directory)}
            if arm == "masked":
                env["GLIBC_TUNABLES"] = "glibc.cpu.hwcaps=" + MASK
            cmd = [exe]
            if arm.startswith("meter-"):
                records = directory / arm
                records.mkdir()
                dr = root / "dynamorio"
                options = ["-cpuid_profile", "x86-64-v2"] if arm == "meter-v2" else []
                cmd = [dr / "bin64/drrun", "-root", dr, "-quiet", "-disable_traces",
                       "-c", root / "original.so", "-outdir", records, "-rep_bytes", "-latency_bound", *options, "--", exe]
            with subprocess.Popen(cmd, cwd=directory, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                try:
                    deadline = time.monotonic() + 15
                    while time.monotonic() < deadline and child.poll() is None:
                        status = Path(f"/proc/{child.pid}/syscall").read_text().split()
                        if status[:2] == ["0", "0x0"]:  # x86-64 read(stdin, ...) after startup
                            break
                        time.sleep(.002)
                    else:
                        raise ValueError("program did not reach its input read")
                    # Only inspect the registered static binary's relocation words in our child.
                    with open(f"/proc/{child.pid}/mem", "rb", buffering=0) as memory:
                        targets = {addr: int.from_bytes(os.pread(memory.fileno(), 8, addr), "little") for addr in got}
                    stdout, _ = child.communicate(stdin, timeout=90)
                    if child.returncode != 0 or digest(stdout) != spec["expected_sha256"]:
                        raise ValueError("different selector-run result")
                finally:
                    if child.poll() is None:
                        child.kill()
            observations[arm] = {f"{a:x}": dict(resolver=names[got[a]], target=names[v], pc=f"{v:x}")
                                 for a, v in targets.items()}
    return dict(case=case, elf_sha256=spec["elf_sha256"], input_sha256=spec["stdin_sha256"],
                expected_sha256=spec["expected_sha256"], mask=MASK, runs=observations)


def ticks(cpu):
    siblings = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text().strip()
    ids = set()
    for item in siblings.split(","):
        first, _, last = item.partition("-")
        ids.update(range(int(first), int(last or first) + 1))
    return [v for v in Path("/proc/stat").read_text().splitlines() if v.split()[0] in {f"cpu{i}" for i in ids}]


def timing(plan, inputs, roots, directory, sink):
    os.sched_setaffinity(0, {plan["cpu"]})
    if os.sched_getaffinity(0) != {plan["cpu"]}:
        raise ValueError("wrong benchmark CPU")
    before = ticks(plan["cpu"])
    for rep, (study, group, solver), order, arm in schedule(plan):
        spec = inputs[study]["cases"][f"{group}-{solver}"]
        root = roots[study]
        tunable = "GLIBC_TUNABLES" if arm == "matched" else "DUMMY_TUNABLES"
        env = {"LC_ALL": "C", "PATH": "/usr/bin:/bin", tunable: "glibc.cpu.hwcaps=" + MASK}
        exe = root / "bin" / f"{group}-{solver}"
        with (root / spec["stdin"]).open("rb") as stdin, (directory / "out").open("wb") as out, (directory / "err").open("wb") as err:
            with subprocess.Popen([exe], stdin=stdin, stdout=out, stderr=err, env=env) as child:
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
        if child.returncode or digest((directory / "out").read_bytes()) != spec["expected_sha256"]:
            raise ValueError("different output or exit: " + exe.name)
        user, system = round(usage.ru_utime * 1e6), round(usage.ru_stime * 1e6)
        row = dict(study=study, group=group, solver=solver, arm=arm, round=rep, order=order,
                   utime_us=user, stime_us=system, cpu_us=user + system, minflt=usage.ru_minflt,
                   majflt=usage.ru_majflt, maxrss_kb=usage.ru_maxrss, nvcsw=usage.ru_nvcsw, nivcsw=usage.ru_nivcsw)
        sink.write(json.dumps(row) + "\n")
    return {"before": before, "after": ticks(plan["cpu"])}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--matcher-payload", type=Path, required=True)
    cli.add_argument("--path-payload", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cpu", type=int, default=2)
    args = cli.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir()
    plan = read(HERE / "protocol.json")
    plan["cpu"] = args.cpu
    with tempfile.TemporaryDirectory(dir=args.output) as temp:
        directory = Path(temp)
        roots = {name: directory / name for name in STUDIES}
        inputs, retained = {}, {}
        for study, payload in zip(STUDIES, (args.matcher_payload, args.path_payload), strict=True):
            inputs[study] = unpack(study, payload, roots[study], retained)
            result = dispatch(study, roots[study], inputs[study], args.output)
            (args.output / (study + ".json")).write_text(json.dumps(result, indent=2) + "\n")
        with (args.output / "trials.jsonl").open("x") as outfile:
            info = timing(plan, inputs, roots, directory, outfile)
        info["kernel"] = platform.release()
        info["cpu"] = args.cpu
        info["cpu_model"] = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                                 if line.startswith("model name"))
        (args.output / "host.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
