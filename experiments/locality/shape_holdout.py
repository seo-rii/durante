"""Fresh inputs to five previously registered static C++ programs on Milan.

Replay the standalone wait4 boundary, including setarch -R. Each journal
comes from its own boot. Keep all native repetitions (7, 5 and 9 per
input respectively) and ignore the instrumented arms for timing. The
guest checked exit status, empty stderr and stdout before logging a row.
No solver is executed to recover the CPU labels or the expected outputs.
"""
import ast
from io import BytesIO
import json
from pathlib import Path
import tarfile
import tempfile
from types import ModuleType
from typing import NamedTuple

from . import capacity_holdout, clock_holdout, deadline_holdout as deadline, default_model as model
from . import layout_holdout, margin_holdout, order_holdout, orders
from .archive_panel import verified
from .order_holdout import comparisons as comparisons
from .working_set import registered
from collect import require, uint


ARCHIVE = model.HERE / "shape-holdout.json.gz"
REFERENCE = "9576d043de8508f6a6375695dcb120453339ab9261b004980ad6053787254be3"
PRIOR = "f53bba7d7559518e64f187d5eff77b5202f61de8f6601099907f5b95f53bac7d"
COIN, SHAPE, FRONTIER = "coin_solver_clock", "contest_shape_clock", "frontier_locality_clock"


class Registration(NamedTuple):
    # Count all timed pairs, including any excluded after the overlap check.
    pairs: int
    repetitions: int
    commit: str
    registration: str
    generator: str
    primary: str
    repeat: str
    guest: str | None = None
    stores_order: bool = True
    history: int = 0


PANELS = {
    COIN: Registration(
        36, 7, "9d12320b352c0b7b1bf0938dae3d97f86f66556d",
        "3afe167d4629c2a301284eb40052fbc4d12f1677d3294938f3e82251641dfd86",
        "af7f543a9e47a9f0b1ec24ad5d7272d75680b3097102c1598a735057ac1898e7",
        "0adea2d4df93c036985dd4e2201579ccf8440c29a21f3c3e188ef8b16c15f3b2",
        "8820494c9e9a3af0c0a915350194f5b66ca8073847268ff1602ddf808f25b358",
        guest="frontier_fill_clock"),
    SHAPE: Registration(
        16, 5, "e5ae1062badd83bfa0ff33d03a478a3b0916cd55",
        "bd8999a6397d0877191af8cb26d7c648b03e92d16eed3a8b796b9092a0168c8c",
        "f2181790f9b042a44670d726e12565bf63fa6560f1da133c7945ac0d026c475d",
        "3c38ff6cadbcebc0f5bd1c3dec38abca7abbda12775391bdc1a06d0263ca48a8",
        "c2acb375a52a5b27136c1edb1060c2133686ef644125a063f1dce768929221f6",
        stores_order=False),
    FRONTIER: Registration(
        18, 9, "c0db21b178829e7a5a81f4a9b706555b37117718",
        "13a5e071ba5207683cd4baab0d5e2a103127732c20c45adbc27cfdb40d9c1b69",
        "d12dc6e5ca6c696f8dcd8a5c45d4be128e791dab823567410b8f9dacb397a9de",
        "dadddb692bc3ac3955dfc72ec21379d53c37f1492288dc6f5f270fb03a1e153e",
        "6dab77c4cd1d9f429b7776e5e7816e23ab45c482113a786e19824cb5afdeadca"),
}
SIZE_ORACLE = "42748af74c8e39b906ffb2eb5f4fda06f0c2720b8670d751b88ae2ace380954c"
SOURCES = {
    **{s: clock_holdout.SOURCES[s] for s in ("frontier", "bundles", "residue")},
    "block8": "3677a5eebbb856aaa8c403427d635c36b3c7792da0ef78305d3dda494302bfa3",
    "radix": "40eedf7847fc4adebba9ab26dbe6d4ff7e475dea0a18594070d33750fa5529ed",
}
HEADERS = {**deadline.HEADERS, **margin_holdout.HEADERS}
GRAPH_FLAGS = [*orders.FLAGS[:-1], "-march=x86-64-v2", orders.FLAGS[-1]]


def prior_pairs(sources=None):
    # Check the 35 recent inputs even before capturing any new direct runs.
    pairs = capacity_holdout.prior_pairs()
    for rows in (capacity_holdout.references(), layout_holdout.references(), clock_holdout.references(sources)):
        pairs.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(len(pairs) == 3191 and model.fingerprint(sorted(pairs)) == PRIOR, "different prior shape pairs")
    return pairs


def encoded(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def registration(panel, plan=None):
    plan = plan or PANELS[panel]
    reg = model.decode_report(registered(panel + "/registration.json", plan.registration))
    files = {f["file"]: f["sha256"] for f in reg["files"]}
    require(len(files) == len(reg["files"]) and ("order" in reg) == plan.stores_order, "different shape manifest")
    registered("connectivity_latency/guest.py", files["prior_guest.py"])
    if "paired.py" in files:
        registered("operand_checkpoint_cost/guest.py", files["guest.py"])
        registered(panel + "/guest.py", files["paired.py"])
    else:
        registered((plan.guest or panel) + "/guest.py", files["guest.py"])
        if "loop_guest.py" in files:
            registered("contest_loop_clock/guest.py", files["loop_guest.py"])
    manifest = {k: reg[k] for k in ("cases", "expected", "order") if k in reg}
    verified(encoded(manifest), files["panel.json"])
    field = "corpus_sha256" if "corpus_sha256" in reg else "corpus_manifest_sha256"
    verified(encoded({"cases": reg["cases"]}), reg[field])
    return reg, files


def enrolled_pairs(sources=None):
    """Include this registration before collecting any new Durante measurements."""
    pairs = prior_pairs(sources)
    for panel in PANELS:
        reg, files = registration(panel)
        pairs.update((files["bin/" + c["solver"]], files["inputs/" + c["case"]]) for c in reg["cases"])
    require(len(pairs) == 3261 and model.fingerprint(sorted(pairs)) ==
            "df88125d619f500fd0e7a93b8c05b261ee2d928f5901b4fd36595ec7b5beacf0", "different shape enrollment")
    return pairs


def samples(panel, reg, trials, plan=None):
    """Check every scheduled arm before keeping only the native CPU times."""
    plan = plan or PANELS[panel]
    keys = {(c["case"], c["solver"]) for c in reg["cases"]}
    history = {(c["case"], c["solver"]) for c in reg["cases"] if c.get("split") == "history"}
    require(len(keys) == len(reg["cases"]) == plan.pairs + plan.history and len(history) == plan.history,
            "different shape registration")
    times = {key: [] for key in keys - history}
    fields = {"index", "graph", "solver", "rep", "mode", "arm", "pid", "start_ns", "end_ns",
              "user_us", "system_us", "cpu_ns", "stdout_sha256"}
    order, pids, end = [], set(), 0
    for index, t in enumerate(trials):
        key = t["graph"], t["solver"]
        mode, arm = t["mode"], t["arm"]
        pid, rep = uint(t["pid"], "pid"), uint(t["rep"], "rep")
        ns = 1000 * (uint(t["user_us"], "user") + uint(t["system_us"], "system"))
        require(key in keys and uint(t["index"], "index") == index and pid and pid not in pids
                and end <= uint(t["start_ns"], "start") < uint(t["end_ns"], "end")
                and uint(t["cpu_ns"], "CPU") == ns > 0 and t["stdout_sha256"] == reg["expected"][key[0]],
                "different shape receipt")
        end = t["end_ns"]
        pids.add(pid)
        order.append([*key, rep, mode, arm])
        if key not in times:
            # The loop study ran each historical control once for profiling only.
            require(key in history and (rep, mode, arm) == (0, "histogram", "profile"), "wrong history arm")
            history.remove(key)
        elif arm == "native":
            require(mode == "native" and set(t) == fields and rep == len(times[key]), "wrong native shape arm")
            times[key].append(ns)
    require(not history and all(len(t) == plan.repetitions for t in times.values()), "incomplete native shape trials")
    require(("order" in reg) == plan.stores_order and (not plan.stores_order or order == reg["order"]),
            "different shape order")
    # The schedule hash also binds every interleaved candidate or profiling
    # launch, including in registrations which omit the explicit order.
    verified(encoded(order), reg["schedule_sha256"])
    return times


def journal(panel, reg, phase, host, plan=None, *, evidence=None):
    plan = plan or PANELS[panel]
    raw, pin, attempt, vm = (host[k] for k in ("raw", "registration", "attempt", "platform"))
    require(phase in orders.BOOTS and attempt["phase"] == phase
            and pin["commit"] == pin["remote_head"] == attempt["commit"] == plan.commit
            and pin["registration_sha256"] == plan.registration and pin["rows"] == raw["rows"]
            and pin["payload_sha256"] == reg["archive_sha256"] == attempt["payload_sha256"]
            and uint(host["guest_exit"]["returncode"], "exit") == 0
            and vm["cpu_platform"] == "AMD Milan" and vm["machine_type"] == "n2d-standard-4"
            and uint(vm["threads_per_core"], "threads") == 1 and vm["image_id"] == "2250282185721494505"
            and raw["local_sha256"] == raw["remote_sha256"]
            and set(host["independent_downloads"].values()) == {raw["local_sha256"]}, "different shape host")
    folder = evidence or f"{panel}/evidence/{phase}"
    blob = registered(folder + "/guest.tar.gz", raw["local_sha256"])
    require(len(blob) == raw["bytes"], "wrong shape journal length")
    with tarfile.open(fileobj=BytesIO(blob), mode="r:gz") as archive:
        place = model.decode_report(archive.extractfile("output/platform.json").read())
        require(place["affinity"] == [1] and place["siblings"] == "1" and place["model"] == "AMD EPYC 7B13"
                and place["boot_sha256"] == raw["boot_sha256"], "different shape CPU or boot")
        trials = list(map(model.decode_report, archive.extractfile("output/trials.jsonl")))
        require(len(trials) == raw["rows"], "incomplete shape journal")
    return samples(panel, reg, trials, plan)


def journals(panel, reg, plan, seen):
    """Read both pinned standalone journals and reject reused hosts across the cohort."""
    cloud = {p: model.decode_report(registered(f"{panel}/evidence/{p}/cloud.json", getattr(plan, p)))
             for p in orders.BOOTS}
    for host in cloud.values():
        for group, key in (("identity", "instance"), ("identity", "disk"), ("raw", "boot_sha256")):
            identity = key, host[group][key]
            require(identity not in seen, "reused shape host")
            seen.add(identity)
    return [journal(panel, reg, p, cloud[p], plan) for p in orders.BOOTS]


def corpus(folder, sha, **dependencies):
    """Load only the pinned generators, including in a sparse checkout."""
    path = folder + "/corpus.py"
    script = ast.parse(registered(path, sha), filename=path)
    # Supply the two cross-panel dependencies from verified sources. Skip
    # the standalone export scripts' sys.path updates and CLI entry points.
    script.body = [node for node in script.body
                   if not isinstance(node, (ast.Expr, ast.If))
                   and not (isinstance(node, ast.ImportFrom) and node.module.startswith("experiments."))]
    mod = ModuleType(folder)
    mod.__file__ = str(model.HERE.parent / path)
    vars(mod).update(dependencies)
    exec(compile(script, path, "exec"), vars(mod))
    return mod


def workloads():
    """Reproduce the historical generators and independent Python oracles."""
    coins = corpus("frontier_short_clock", clock_holdout.COIN_ORACLE)
    sizes = corpus("contest_size_clock", SIZE_ORACLE)
    for panel, plan in PANELS.items():
        fixtures = corpus(panel, plan.generator, optimum=coins.optimum, make_case=coins.make_case, sizes=sizes)
        if panel == SHAPE:
            for name, row in fixtures.cases().items():
                for solver in row["solvers"]:
                    yield panel, name, solver, row["stdin"].encode(), row["expected_stdout"].encode()
        else:
            for row in fixtures.cases():
                solver = row["solver"] if panel == COIN else "frontier"
                yield panel, row["case"], solver, row["stdin"].encode(), row["expected_stdout"].encode()


def build_spec(solver):
    if solver in deadline.COINS:
        return deadline.COINS[solver] + "/" + solver + ".cpp", orders.FLAGS
    name, defines = margin_holdout.SOURCES[solver]
    return name, [*GRAPH_FLAGS, *defines]


def build_sources(sources, solvers=SOURCES, headers=HEADERS):
    """Keep registered include paths and definitions when rebuilding the static ELFs."""
    files = {}
    for name, sha in headers.items():
        files[name] = verified(deadline.read(sources, name), sha)
    for solver, sha in solvers.items():
        name, _ = build_spec(solver)
        files[name] = verified(deadline.read(sources, name), sha)
    return files


def references(sources=None):
    prior = prior_pairs(sources)
    binaries, previous = {b for b, _ in prior}, {s for _, s in prior}
    if sources is not None:
        build_sources(sources)
    rows = []
    cases = iter(workloads())
    seen = set()
    for panel, plan in PANELS.items():
        reg, files = registration(panel)
        first, second = journals(panel, reg, plan, seen)
        for case in reg["cases"]:
            name, solver = case["case"], case["solver"]
            item = next(cases, None)
            require(item is not None and item[:3] == (panel, name, solver), "different shape order")
            data, answer = item[3:]
            binary, stdin = files["bin/" + solver], files["inputs/" + name]
            require(binary in binaries and stdin not in previous, "different shape input overlap")
            require(case["input_sha256"] == stdin and case["stdout_sha256"] == reg["expected"][name],
                    "different shape enrollment")
            verified(data, stdin)
            verified(answer, case["stdout_sha256"])
            rows.append(dict(case=f"{panel}/{name}/{solver}", panel=panel, language="CPP20", problem=case["problem"],
                             pattern=name, solver=solver, source_sha256=SOURCES[solver], generator_sha256=plan.generator,
                             binary_sha256=binary, input_sha256=stdin, expected_sha256=case["stdout_sha256"],
                             gce_samples_ns=first[name, solver], peer_samples_ns=second[name, solver]))
    require(next(cases, None) is None and model.fingerprint(rows) == REFERENCE, "different shape references")
    return rows


def inputs(rows, args, *, with_oracle=False):
    require(model.fingerprint(rows) == REFERENCE, "different shape holdout")
    require(args.sources is not None, "supply the pinned Aonohako sources")
    yield from prepared(rows, args, workloads(), build_sources(args.sources), with_oracle=with_oracle)


def prepared(rows, args, cases, files, *, with_oracle):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path, raw in files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        binaries = {}
        for row, item in zip(rows, cases, strict=True):
            panel, name, solver, data, answer = item
            require((row["panel"], row["pattern"], row["solver"]) == (panel, name, solver), "different shape case")
            verified(data, row["input_sha256"])
            verified(answer, row["expected_sha256"])
            key = row["binary_sha256"]
            if key not in binaries:
                path, flags = build_spec(solver)
                binaries[key] = order_holdout.build(args, root / path, flags, key)
            packet = row, binaries[key], data
            yield (*packet, answer) if with_oracle else packet
