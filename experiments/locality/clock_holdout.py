"""Eight fresh inputs for seven known static C++ solutions on two Milan boots.

The frozen guest checked exit status, stderr and stdout before logging each
wait4 receipt. Its CPU includes setarch -R. Only solution processes supply
labels. The Intel boot, reference processes and normalized estimates do not.

Recheck the registration, independent answers and both native journals with
python3 -B -m experiments.locality.transfer clock_holdout --verify-references --sources "$AONOHAKO"
For recapture use --capture --sources "$AONOHAKO" --libdir "$LIBDIR" with
the standard transfer client and CPU arguments. The build needs Debian
g++ 12.2 and the registered libc6-dev 2.36-9+deb12u14 static libraries.
"""
import ast
from io import BytesIO
import json
from pathlib import Path
import tarfile
import tempfile

from . import capacity_holdout, deadline_holdout as deadline, default_model as model, order_holdout, orders
from .archive_panel import git, verified
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "clock-holdout.json.gz"
REFERENCE = "dc171e6dee928868348e14b610fb59c812fe659a25b7363cebdd5e3fe5f3ccd0"
PANEL = "native_reference_clock"
ROOT = PANEL + "/"
FREEZE = "a2d03821214755cd08ae720c5c3d91f7af5861a9"
REGISTRATION = "6a74b145d3ac6383e517149051f7d95e0956ac0ded437c023b00fa163d051738"
CLOUD = {
    "primary": "4f39e975e212bdb2227fc98a78d4205a6369e7fd65cfe94b7e826c60b2d288b4",
    "repeat": "38806a72fc9f001987b0347ddc8477bfec4629184219090e317f174050077422",
}
CORPUS = "9bc5707dbe923baaf513ea864df581298066ced03316a86086cbf2f150a0b1cb"
COIN_ORACLE = "250f784f04f5d7d3c248c3b27202e56e6c8207630becc1b0005643c400010b96"
AONOHAKO = "da453634c8ae79b5df488d6f6fad2306f6c0aaec"
ORACLE = "9dab7bc2a7dd09b3f418508cf9b62ea7863d2bb54e96bfcbd45cecebb494f895"
SOURCES = {
    "frontier": "e74b1cb31c348e53c7cc7dfd617667b0c9e7a7c437edbb4f538e45cdbd1ec6bc",
    "bundles": "de6fcfe341382e0173090b8da82a8392448104076838cdcb2e55f15159b0ee99",
    "residue": "4a5ea2c88e0445cda24f6d69772042106e21ef3bab02ec45b6592b27e80ce690",
    "range_min": "ed800265094ce599bf8cfa9b7c6b097e40bb092ffbc4f4af9454f9aada16bf03",
    "shortest_paths": "78db3c66d55db8e4090bb95f90c9d954d4f4c47814bc8e967810528087da8c78",
}


def source(sources, name, sha):
    path = "docs/durante/" + name
    data = git(sources, path, AONOHAKO) if (sources / ".git").exists() else (sources / path).read_bytes()
    return verified(data, sha)


def workloads(sources):
    # Read just the registered constants even on a sparse checkout. The coin
    # answers use complete knapsack. For the seeded instances the original
    # independent solvers use offline RMQ and queue relaxation.
    tree = ast.parse(registered(ROOT + "corpus.py", CORPUS))
    cases = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)}
    coins = {"__name__": "coin_oracle"}
    path = "frontier_short_clock/corpus.py"
    exec(compile(registered(path, COIN_ORACLE), path, "exec"), coins)
    for name, target, values in cases["COINS"]:
        data = f"{target} {len(values)}\n" + " ".join(map(str, values)) + "\n"
        answer = str(coins["optimum"](target, values)) + "\n"
        for solver in cases["COIN_SOLVERS"]:
            yield name, "3610093", solver, 0, data.encode(), answer.encode()
    if sources is not None:
        path = "gce-qualified-judge/corpus.py"
        judge = {"__name__": "judge_oracle", "__file__": path}
        exec(compile(source(sources, path, ORACLE), path, "exec"), judge)
    for name, problem, params, gold in cases["GENERATED"]:
        if sources is not None:
            require(judge["ORACLES"][problem](*params) == gold, "different native clock answer")
        data = (" ".join(map(str, params)) + "\n").encode()
        for variant, solver in enumerate(cases["SUBMISSIONS"][problem], 1):
            yield name, problem, solver, variant, data, f"{gold}\n".encode()


def samples(reg, phase, trials):
    """Recreate all nine anchors and seven rotations with both bookends."""
    require(phase in orders.BOOTS, "not a Milan boot")
    keys = sorted((r["case"], r["solver"]) for r in reg["cases"])
    result = {key: [] for key in keys}
    require(len(keys) == len(result) == 20, "different native clock cases")
    order = [["reference", "reference", i, "native", "anchor"] for i in range(9)]
    for group in range(140):
        rep, i = divmod(group, 20)
        key = keys[(3 * rep + (i if phase == "primary" else -1 - i)) % 20]
        order.extend([["reference", "reference", group, "native", "before"],
                      [*key, rep, "native", "solution"],
                      ["reference", "reference", group, "native", "after"]])
    require(model.fingerprint(reg["orders"][phase]) == model.fingerprint(order), "different native clock schedule")
    pids, end = set(), 0
    for i, (entry, trial) in enumerate(zip(order, trials, strict=True)):
        name, solver, rep, mode, arm = entry
        pid = uint(trial["pid"], "pid")
        ns = 1000 * (uint(trial["user_us"], "user") + uint(trial["system_us"], "system"))
        require(uint(trial["index"], "index") == i and uint(trial["rep"], "rep") == rep
                and (trial["graph"], trial["solver"], trial["mode"], trial["arm"]) == (name, solver, mode, arm)
                and pid and pid not in pids and end <= uint(trial["start_ns"], "start") < uint(trial["end_ns"], "end")
                and "features" not in trial and uint(trial["cpu_ns"], "CPU") == ns > 0
                and trial["stdout_sha256"] == reg["expected"][name], "different native clock receipt")
        pids.add(pid)
        end = trial["end_ns"]
        if arm == "solution":
            result[name, solver].append(ns)
    return result


def journal(reg, phase, host):
    raw, attempt, pin, vm = (host[k] for k in ("raw", "attempt", "registration", "platform"))
    require(pin["commit"] == pin["remote_head"] == attempt["commit"] == FREEZE
            and pin["registration_sha256"] == REGISTRATION and pin["rows"] == raw["rows"] == 429
            and pin["payload_sha256"] == reg["archive_sha256"] == attempt["payload_sha256"]
            and attempt["phase"] == phase and host["guest_exit"]["returncode"] == 0
            and vm["cpu_platform"] == "AMD Milan" and vm["machine_type"] == "n2d-standard-4"
            and vm["threads_per_core"] == 1 and vm["image_id"] == "2250282185721494505"
            and raw["local_sha256"] == raw["remote_sha256"]
            and set(host["independent_downloads"].values()) == {raw["local_sha256"]}, "different native clock host")
    data = registered(ROOT + "evidence/" + phase + "/guest.tar.gz", raw["local_sha256"])
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        require(sorted(m.name for m in archive if m.isfile()) == ["output/platform.json", "output/trials.jsonl"],
                "different native clock files")
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        require(place["affinity"] == [1] and place["siblings"] == "1" and place["model"] == "AMD EPYC 7B13"
                and place["phase"] == phase and place["boot_sha256"] == raw["boot_sha256"], "different clock CPU")
        return samples(reg, phase, map(model.decode_report, archive.extractfile("output/trials.jsonl")))


def references(sources=None):
    reg = model.decode_report(registered(ROOT + "registration.json", REGISTRATION))
    files = {f["file"]: f["sha256"] for f in reg["files"]}
    registered(ROOT + "guest.py", files["guest.py"])
    registered("connectivity_latency/guest.py", files["prior_guest.py"])
    plan = {k: reg[k] for k in ("cases", "orders", "expected")}
    verified((json.dumps(plan, sort_keys=True, indent=2, allow_nan=False) + "\n").encode(), files["panel.json"])
    cloud = {p: model.decode_report(registered(ROOT + "evidence/" + p + "/cloud.json", CLOUD[p]))
             for p in orders.BOOTS}
    require(all(cloud["primary"][k][field] != cloud["repeat"][k][field]
                for k, field in (("identity", "instance"), ("identity", "disk"), ("raw", "boot_sha256"))),
            "reused native clock host")
    first, second = [journal(reg, p, cloud[p]) for p in orders.BOOTS]
    prior = capacity_holdout.prior_pairs()
    binaries, inputs = {b for b, _ in prior}, {s for _, s in prior}
    rows = []
    for item, c in zip(workloads(sources), reg["cases"], strict=True):
        name, problem, solver, variant, data, answer = item
        binary, stdin = c["executable_sha256"], c["input_sha256"]
        require((c["case"], c["problem"], c["solver"], c["split"]) == (name, problem, solver, "holdout")
                and files["bin/" + solver] == binary and files["inputs/" + name] == stdin
                and reg["expected"][name] == c["stdout_sha256"], "different native clock enrollment")
        require(binary in binaries and stdin not in inputs, "different native clock overlap")
        verified(data, stdin)
        verified(answer, c["stdout_sha256"])
        rows.append(dict(case=f"{PANEL}/{name}/{solver}", panel=PANEL, language="CPP20", problem=problem,
                         pattern=name, solver=solver, variant=variant, source_sha256=SOURCES[problem if variant else solver],
                         binary_sha256=binary, input_sha256=stdin, expected_sha256=c["stdout_sha256"],
                         gce_samples_ns=first[name, solver], peer_samples_ns=second[name, solver]))
    require(model.fingerprint(rows) == REFERENCE, "different native clock references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different native clock holdout")
    require(args.sources is not None, "supply the pinned Aonohako sources")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path, sha in deadline.HEADERS.items():
            (root / Path(path).name).write_bytes(source(args.sources, path, sha))
        binaries = {}
        for row, item in zip(rows, workloads(args.sources), strict=True):
            name, problem, solver, variant, data, answer = item
            require((row["pattern"], row["problem"], row["solver"], row["variant"]) == item[:4],
                    "different native clock solver")
            verified(data, row["input_sha256"])
            verified(answer, row["expected_sha256"])
            key = row["binary_sha256"]
            if key not in binaries:
                if variant:
                    path = deadline.PILOT + problem + ".cpp"
                    flags = [*orders.FLAGS[:-1], "-march=x86-64-v2", orders.FLAGS[-1], f"-DSOLUTION={variant}"]
                else:
                    path = deadline.COINS[solver] + "/" + solver + ".cpp"
                    flags = orders.FLAGS
                cpp = root / Path(path).name
                cpp.write_bytes(source(args.sources, path, row["source_sha256"]))
                binaries[key] = order_holdout.build(args, cpp, flags, key)
            packet = row, binaries[key], data
            yield (*packet, answer) if with_oracle else packet


def comparisons(rows, estimates):
    return order_holdout.comparisons(rows, estimates)
