"""Replay frozen v15 prices on two registered GCE dependency experiments.

--verify-build checks the original ELFs without executing them. For a fresh
capture use setarch -R and --capture with a new --archive. Omit both switches
to score the archive. No fitting or problem-specific adjustment is performed.
"""
import argparse
from collections import defaultdict
import gzip
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import tempfile

from experiments.dependency_pairs import study
from .archive_panel import check, digest, verified

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "dependency_pairs"
RESULTS = HERE.parent / "results/gce-dependency-pairs"
ARCHIVE = HERE / "dependency.json.gz"
# SHA-256 of protocol.json and of the uncompressed dataset, respectively.
PINS = {
    "": ("fd9c645d37b77bedce6655bdf6d013a8748859d7992a7b938013247f99369464",
         "1683bc9c5b549a6d87772e10ad84c6372a2043aeeace65bca565e57416dc7fbf"),
    "followup": ("137c891a58e4241b0d6e32db6f0f684c32fee7e3ce19248237056c7a978986a8",
                 "ec9bae87e4423ad1a818a3e6637fdec3d4b535268919dfd9b5b38f8a91f8f7a8"),
}
# GNU ld retained GCC's temporary object names in STT_FILE. These basenames
# come from the SHA-verified original payload/elfs/<workload_id>/Main files.
OBJECTS = {
    "div_small_serial": "ccYtjGoE.o", "div_small_parallel": "ccr5nkHI.o",
    "div_large_serial": "ccRgTzTI.o", "div_large_parallel": "ccgEymIk.o",
    "load_l1_serial": "ccIqS4Wx.o", "load_l1_parallel": "ccHPpe9B.o",
    "load_large_serial": "cc3RgGp7.o", "load_large_parallel": "ccnjQgwj.o",
}
ALIASES = {f"div_xor_{kind}": f"div_large_{kind}" for kind in ("serial", "parallel")}
ARMS = ("native", "v14", "v15")


def registrations():
    cases = {}
    for folder, (protocol_hash, dataset_hash) in PINS.items():
        root = RESULTS / folder
        plan = json.loads(verified((SOURCE / folder / "protocol.json").read_bytes(), protocol_hash))
        fixtures = json.loads(verified((root / "fixtures.json").read_bytes(), plan["fixture_manifest_sha256"]))
        data = json.loads(verified(gzip.decompress((root / "dataset.json.gz").read_bytes()), dataset_hash))
        check(data["protocol_sha256"] == protocol_hash and plan["schema"] == plan["cpu"] == 1
              and [{"stdin_hex": "", **c} for c in fixtures["cases"]] == plan["cases"],
              "different registered fixtures")
        if folder:
            check((plan["primary_protocol_sha256"], plan["primary_dataset_sha256"]) == PINS[""],
                  "different primary study")
        for path, expected in plan["sources_sha256"].items():
            if path.startswith("experiments/dependency_pairs/"):
                verified((HERE.parents[1] / path).read_bytes(), expected)
        samples = defaultdict(list)
        specs = {c["workload_id"]: c for c in plan["cases"]}
        for _, row in study.validated_rows(data, plan):
            name = row["workload_id"]
            work = row["operand_bytes"]["production"]
            check(work["instructions"] == specs[name]["expected_instructions"] and not work["rep_bytes"]
                  and work["memory_operand_bytes"]["bytes"] == specs[name]["expected_operand_bytes"],
                  "different archived work")
            samples[name].extend(row[k]["cpu_time_ns"] for k in ("native_before", "native_after"))
        for name, spec in specs.items():
            check(name not in cases and len(samples[name]) == 8, "incomplete GCE panel")
            cases[name] = dict(spec, gce_samples_ns=samples[name])
    check(len(cases) == 16 and len({c["binary_sha256"] for c in cases.values()}) == 14, "different ELF count")
    for alias, original in ALIASES.items():
        check(cases[alias]["base_workload"] == original and all(cases[alias][k] == cases[original][k] for k in
              ("binary_sha256", "input_sha256", "expected_sha256", "expected_instructions")), "different DIV alias")
    return cases


def build(work, cases):
    """Use the registered flags and source bytes. No fixture program is run."""
    binaries = {}
    for name, spec in cases.items():
        if name in ALIASES:
            continue
        directory = work / name
        directory.mkdir()
        if "gcc_defines" in spec:
            source = (SOURCE / "followup/locality.S").read_bytes()
            gcc, obj = ["gcc", *spec["gcc_defines"]], "locality.o"
            link_cmd = ["ld", "--build-id=none", "-o", "Main", "locality.o"]
        else:
            source = (SOURCE / "kernels.S").read_bytes()
            if spec.get("zeroing") == "mov":
                # Exact substitution and object basename from zeroing_control.py.
                source = source.replace(b"xor %edx, %edx", b"mov $0, %edx")
                obj = "kernels.o"
            else:
                obj = OBJECTS[name]
            gcc = ["gcc", *spec["gcc_arguments"]]
            link_cmd = [*gcc, obj, "-o", "Main"]
        (directory / "input.S").write_bytes(verified(source, spec["source_sha256"]))
        subprocess.run([*gcc, "-c", "input.S", "-o", obj], cwd=directory, check=True)
        subprocess.run(link_cmd, cwd=directory, check=True)
        binaries[name] = directory / "Main"
        verified(binaries[name].read_bytes(), spec["binary_sha256"])
    return binaries


def schedule(cases):
    for repeat in range(3):
        for i, name in enumerate(n for n in cases if n not in ALIASES):
            shift = (i + repeat) % 3
            for arm in ARMS[shift:] + ARMS[:shift]:
                yield repeat, name, arm


def contract(*, revised=False):
    from . import default_model, independent
    header = independent.contract(current=revised)
    if revised:
        header.update(source_commit=default_model.NEW_SOURCE, client=default_model.NEW_CLIENT)
    return dict(header, panels=["dependency_pairs", "followup"],
                reference_sha256=default_model.fingerprint(PINS), repeats=3)


def capture(args, work, cases, binaries, *, revised=False):
    from . import benchmark, default_model, independent

    host = benchmark.overhead.host_identity(args.cpu)
    header = dict(contract(revised=revised), cpu=args.cpu, model=host["cpu"]["model name"],
                  kernel=host["kernel"], timeout=args.timeout)
    clients = {"v15": work / "libdurante.so", "v14": work / "libdurant4.so"}
    shutil.copyfile(args.client, clients["v15"])
    shutil.copyfile(args.v14, clients["v14"])
    os.sched_setaffinity(0, {args.cpu})
    engine = {k: header[k] for k in default_model.ENGINE}
    independent.verify_installation(args, clients, engine)
    check(benchmark.CLIENT == header["client_options"], "different client options")
    rows = []
    for repeat, name, arm in schedule(cases):
        spec = cases[name]
        case = benchmark.Case(binaries[name], b"", spec["expected_sha256"], spec["expected_instructions"])
        row = benchmark.measure("dependency_" + name, case, arm, args.drrun, clients, True, timeout=args.timeout)
        rows.append(dict(repeat=repeat, binary_sha256=spec["binary_sha256"], **row))
    independent.verify_installation(args, clients, engine)
    return {"meta": header, "rows": rows}


def validate(run, cases, *, revised=False):
    from . import default_model

    header, rows = run["meta"], run["rows"]
    expected = contract(revised=revised)
    check(set(header) == {*expected, "cpu", "kernel", "model", "timeout"}
          and default_model.fingerprint({k: header[k] for k in expected}) == default_model.fingerprint(expected)
          and study.uint(header["cpu"]) and study.uint(header["timeout"], 1)
          and all(isinstance(header[k], str) and header[k] for k in ("kernel", "model")),
          "incompatible capture")
    for row, (repeat, name, arm) in zip(rows, schedule(cases), strict=True):
        spec = cases[name]
        keys = {"repeat", "case", "binary_sha256", "arm", "cpu_ns", "wall_ns"}
        check(study.uint(row["repeat"]) and row["repeat"] == repeat and row["arm"] == arm
              and row["case"] == "dependency_" + name and row["binary_sha256"] == spec["binary_sha256"]
              and study.uint(row["cpu_ns"], 1) and study.uint(row["wall_ns"], 1), "wrong run or order")
        if arm != "native":
            keys.update(default_model.native.BASE)
            check(all(study.uint(row[k]) for k in default_model.native.BASE)
                  and row["instructions"] == spec["expected_instructions"]
                  and row["movs_bytes"] == row["stos_bytes"] == 0, "different local work")
        if arm == "v15":
            keys.update(("locality", "activity"))
            if revised:
                keys.update(default_model.native.REP_FIELDS)
            default_model.features(row)
        check(set(row) == keys, "incompatible arm fields")


def collisions(observations, pooled):
    """Find distinct ELFs indistinguishable from the entire counter vector."""
    from . import default_model

    identical = defaultdict(dict)
    for name, samples in pooled.items():
        inputs = {tuple(sorted(default_model.features(row).items()))
                  for row in observations[name, "v15"]}
        if len(inputs) == 1:
            identical[inputs.pop()][name] = samples
    result = []
    for group in identical.values():
        if len(group) <= 1:
            continue
        # At the minimax prediction, the overestimate at lo and the
        # underestimate at hi are equal. This holds for nonlinear prices
        # too, provided the only inputs are the recorded counts.
        medians = {k: median(v) for k, v in group.items()}
        lo, hi = min(medians.values()), max(medians.values())
        # Give each workload its most favorable native time instead.
        near, far = min(map(max, group.values())), max(map(min, group.values()))
        result.append(dict(medians_ns=medians,
                           minimum_worst_error_pct=round(100 * (hi - lo) / (hi + lo), 2),
                           best_observed_ranges_pct=round(100 * max(far - near, 0) / (far + near), 2)))
    return result


def score(run, cases, *, revised=False):
    from . import default_model

    validate(run, cases, revised=revised)
    model = default_model.read_model()
    observations = defaultdict(list)
    for row in run["rows"]:
        observations[row["case"].removeprefix("dependency_"), row["arm"]].append(row)
    workloads, pooled = {}, defaultdict(list)
    for name, spec in cases.items():
        measured = ALIASES.get(name, name)
        samples = spec["gce_samples_ns"]
        pooled[measured].extend(samples)
        predictions = [default_model.estimate_ns(default_model.features(r), model)
                       for r in observations[measured, "v15"]]
        estimate = median(predictions)
        target = median(samples)
        workloads[name] = dict(measured_as=measured, calibration=measured in default_model.AREA_WALKS,
                               predicted_ns=estimate,
                               prediction_range_ns=max(predictions) - min(predictions),
                               gce_median_ns=target, gce_range_ns=[min(samples), max(samples)],
                               error_pct=round(100 * (estimate / target - 1), 2))
    # Pool both native registrations for each reused DIV ELF. Give every
    # distinct ELF one vote and count its local clock overhead only once.
    # Native vs native on exactly the same ELF. The local measurements
    # contain host and load effects. Keep them outside the Milan estimates
    # and report the extremes as well as the ratio of medians.
    comparison = {}
    errors = {}
    for name, samples in pooled.items():
        target = median(samples)
        local = [r["cpu_ns"] for r in observations[name, "native"]]
        comparison[name] = dict(local_ns=median(local), gce_ns=target,
                                local_over_gce=round(median(local) / target, 4),
                                ratio_range=[round(min(local) / max(samples), 4),
                                             round(max(local) / min(samples), 4)])
        errors[name] = abs(workloads[name]["predicted_ns"] - target) / target

    def summarize(group):
        return dict(n=len(group), within_30pct=sum(e <= .3 for e in group),
                    median_pct=round(100 * median(group), 2), worst_pct=round(100 * max(group), 2))

    cpu = {arm: sum(median(r["cpu_ns"] for r in observations[name, arm]) for name in pooled) for arm in ARMS}
    return dict(model_sha256=default_model.fingerprint(model), capture_model_sha256=run["meta"]["model_sha256"],
                workloads=workloads,
                native_comparison=dict(local_host=run["meta"]["model"], by_elf=comparison),
                identical_counts=collisions(observations, pooled),
                distinct_elf=summarize(list(errors.values())),
                calibration=summarize([e for name, e in errors.items() if workloads[name]["calibration"]]),
                outside_fit=summarize([e for name, e in errors.items() if not workloads[name]["calibration"]]),
                local_cpu_ns=cpu, v15_over_v14=round(cpu["v15"] / cpu["v14"], 4),
                v15_over_native=round(cpu["v15"] / cpu["native"], 4))


def read(path=ARCHIVE):
    from .default_model import unique
    return json.loads(gzip.decompress(Path(path).read_bytes()), object_pairs_hook=unique)


def replay(path=ARCHIVE):
    return score(read(path), registrations())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--verify-build", action="store_true")
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    for key in ("client", "v14", "drrun"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    if not args.capture and not args.verify_build:
        print(json.dumps(replay(args.archive), indent=2, allow_nan=False))
        return
    if args.capture and (not all((args.client, args.v14, args.drrun)) or args.archive.exists()
                         or args.cpu not in os.sched_getaffinity(0) or args.timeout <= 0):
        parser.error("supply --client --v14 --drrun, new archive, available CPU and positive timeout")
    cases = registrations()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        binaries = build(work, cases)
        if args.verify_build:
            print(json.dumps(dict(registered=len(cases), distinct_elf=len(binaries))))
            return
        run = capture(args, work, cases, binaries)
        validate(run, cases)
        with args.archive.open("xb") as output:
            output.write(gzip.compress(json.dumps(run, separators=(",", ":"), allow_nan=False).encode(), mtime=0))


if __name__ == "__main__":
    main()
