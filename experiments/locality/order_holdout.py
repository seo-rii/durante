"""Six new ELF/input pairs from a standalone Milan inversion-counting study.

Keep only the two registered inversion inputs. The predecessor controls, and
the instrumented rounds interleaved with wait4, never supply CPU labels.
"""
from io import BytesIO
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import atlas_replay, default_model as model, native_holdout, orders, peer, revision
from .archive_panel import verified
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "order-holdout.json.gz"
REFERENCE = "c68d7df7d127e72bdd2c7c8282a230b26e26008260740d2a083fdc2da08e10de"
PANEL = "order_statistics_transfer"
ROOT = "capacity_misses/" + PANEL + "/"
REGISTRATION = "8b98f6cf9583586730a9db08b5398f4b8fe7f925404bd9827cfa7771fb16c459"
CLOUD = "da16773294609efccdf8c559c2e73184e619ead5634ff86c97c89d192e94aec8"
PRIOR = "baee9237042c1061cc6c47df88d12b32374e9f6f006c31822e54b20dd1f4ca57"


def prior_pairs():
    """Include the original locality benchmark as well as the full Atlas replay."""
    pairs = atlas_replay.previous()
    records = revision.read(atlas_replay.ARCHIVE)["reference"]
    pairs.update((r["binary_sha256"], r["input_sha256"]) for r in records)
    cases = model.decode_report((model.HERE / "results.json").read_bytes())["cases"]
    pairs.update((c["binary"], c["stdin"]) for c in cases.values())
    require(model.fingerprint(sorted(pairs)) == PRIOR, "different prior solver/input pairs")
    return pairs


def samples(plan, phase, trials, *, repetitions=7):
    """Validate the whole rotation before selecting native runs. Repeat reverses it."""
    names = list(plan["cases"])
    schedule = [(arm, names[(i + j) % len(names)]) for i, arm in enumerate(plan["protocol"]["rounds"])
                for j in range(len(names))]
    if phase == "repeat":
        schedule.reverse()
    result = {name: [] for name in names}
    for i, ((arm, name), trial) in enumerate(zip(schedule, trials, strict=True)):
        require(uint(trial["index"], "index") == i and (trial["arm"], trial["case"]) == (arm, name),
                "different order statistics schedule")
        if arm != "native":
            continue
        ns = 1000 * (uint(trial["user_us"], "user") + uint(trial["system_us"], "system"))
        require(ns > 0 and uint(trial["pid"], "pid") > 0 and uint(trial["exit_code"], "exit") == 0
                and trial["stdout_sha256"] == plan["cases"][name]["expected_sha256"], "invalid native receipt")
        result[name].append(ns)
    require(all(len(v) == repetitions for v in result.values()), "missing native repetitions")
    return result


def verify_host(phase, host, reg, place, count):
    """Both acquisitions used single-threaded Milan cores and monitored CPU1 steal ticks."""
    platform = host["platform"]
    before, after = place["before"].split(), place["after"].split()
    require(host["exit"] == 0 and host["archive_sha256"] == reg["archive_sha256"]
            and platform["cpu_platform"] == "AMD Milan" and platform["machine_type"] == "n2d-standard-4"
            and platform["threads_per_core"] == 1 and place["boot_sha256"] == host["boot_sha256"]
            and place["phase"] == phase
            and before[0] == after[0] == "cpu1" and before[8] == after[8]
            and place["plan_sha256"] == reg["payload"]["plan.json"] and count == reg["expected_rows"]["."],
            "different Milan host or plan")


def journal(phase, host, reg, plan):
    raw = registered(ROOT + "evidence/" + phase + ".tar.gz", host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        trials = list(map(model.decode_report, archive.extractfile("output/trials.jsonl")))
    verify_host(phase, host, reg, place, len(trials))
    require(place["cpus"] == [1], "different standalone CPU")
    return samples(plan, phase, trials)


def references():
    reg = model.decode_report(registered(ROOT + "registration.json", REGISTRATION))
    cloud = model.decode_report(registered(ROOT + "evidence/cloud.json", CLOUD))
    payload = reg["payload"]
    plan = model.decode_report(registered(ROOT + "frozen.json", payload["plan.json"]))
    protocol = plan["protocol"]
    require(cloud["primary"]["boot_sha256"] != cloud["repeat"]["boot_sha256"]
            and protocol["holdout"] == ["shuffled", "runs"] and protocol["modes"]["native"] == []
            and plan["flags"] == orders.FLAGS, "different order statistics registration")
    first, second = [journal(boot, cloud[boot], reg, plan) for boot in orders.BOOTS]
    prior = prior_pairs()
    binaries, inputs = {b for b, _ in prior}, {s for _, s in prior}
    rows = []
    for pattern in protocol["holdout"]:
        for name in protocol["groups"][pattern]:
            case = plan["cases"][name]
            require(case["stdin"] == "inputs/" + pattern and payload[case["stdin"]] == case["stdin_sha256"]
                    and payload["bin/" + name] == case["elf_sha256"], "unregistered solver or input")
            require(case["stdin_sha256"] not in inputs and case["elf_sha256"] not in binaries, "reused solver or input")
            rows.append(dict(case=PANEL + "/" + name, panel=PANEL, language="CPP20", problem="inversions",
                             pattern=pattern, solver=name.removeprefix(pattern + "-"),
                             source_sha256=plan["source_sha256"]["inversions.cpp"],
                             generator_sha256=plan["source_sha256"]["inputs.py"],
                             binary_sha256=case["elf_sha256"], input_sha256=case["stdin_sha256"],
                             expected_sha256=case["expected_sha256"], gce_samples_ns=first[name],
                             peer_samples_ns=second[name]))
    require(model.fingerprint(rows) == REFERENCE, "different order statistics references")
    return rows


def build(args, source, flags, sha):
    """Reproduce the historical ELF and check it before any simulation."""
    opts = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    target = source.parent / "Main"
    subprocess.run(["g++", *opts, *flags, source, "-o", target], check=True)
    return verified(target.read_bytes(), sha)


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different order statistics holdout")
    # This pinned pure Python generator includes an independent bit-prefix oracle.
    fixture = registered(ROOT + "inputs.py", rows[0]["generator_sha256"])
    gen = {}
    exec(compile(fixture, ROOT + "inputs.py", "exec"), gen)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "inversions.cpp"
        source.write_bytes(registered(ROOT + source.name, rows[0]["source_sha256"]))
        binaries, cases = {}, {}
        for row in rows:
            pattern, key = row["pattern"], row["binary_sha256"]
            if pattern not in cases:
                values = gen["workload"](pattern)
                cases[pattern] = gen["encode"](values), gen["oracle"](values)
            data, answer = cases[pattern]
            verified(answer, row["expected_sha256"])
            if key not in binaries:
                flags = [*orders.FLAGS, "-DSOLVER_" + row["solver"].upper()]
                binaries[key] = build(args, source, flags, key)
            packet = row, binaries[key], verified(data, row["input_sha256"])
            yield (*packet, answer) if with_oracle else packet


def comparisons(rows, estimates):
    repeat = [dict(r, gce_samples_ns=r["peer_samples_ns"]) for r in rows]
    return dict(repeat=peer.compare(repeat, estimates), solvers=orders.ordering(rows, estimates),
                inputs=native_holdout.comparisons(rows, estimates))
