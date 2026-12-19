"""Uninstrumented Aonohako deadlines on two Milan boots per registration.

Keep the v13 native branch of the three original-input studies, the two
prospective inversion inputs and the two complete coin panels. Exclude the
v12 replicas, historical controls and cells without a separate ample run.
The primary boot's five ample observations set the new inversion deadlines.
All other deadlines are fixed by their original registrations.
"""
import base64
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tarfile
import tempfile

from . import contest, default_model as model, observations, paired_limits, revision, transfer_limits
from .archive_panel import digest, git, verified
from collect import require, uint


ARCHIVE = model.HERE / "deadline-holdout.json.gz"
REFERENCE = "1dfc342a5bdbf7be66a36a477f4d1fde3b0361634d50df46806a1ca8684101c3"
INVERSION = "gce-original-inversion-boundary"
RANGE = "gce-original-range-min-boundary/v13"
PATHS = "gce-shortest-paths-boundary"
NEW = "gce-inversion-clock"
LOOP = "gce-v13-coin-loop-boundary"
SIZE = "gce-v13-coins-size120"
# Fingerprints of the registration, infrastructure hashes and study-specific
# plan and request files selected in metadata(). The host indexes bind the raw journals.
PINS = {
    INVERSION: "fd88900704968b16b61a24cebafc1893d25f6bed6fa069c05dadb479fb54e978",
    RANGE: "a8638d090c8f5d84e452a33f5b9df8c427c7048cfc400e97716166cb0843b36b",
    PATHS: "aa47ea373de09f108cd468938840ebea5b6eb755d78b589546c78d79d486ed57",
    NEW: "e2b19ecb7fc15c7d3147cd7db0ffb6a9701e521ec5e5b5c66f1e59a1b2f5c261",
    LOOP: "3bd27c4c8f30cf4aa1a769f7fecd774cb95f537f0621a7e259aa4c753805e9e0",
    SIZE: "12b0227d6543db336bb08fde100341bceb4e22c2ea36c585e294fcb81142c0ce",
}
PILOT = "gce-qualified-judge/corpus/"
HEADERS = {
    PILOT + "generator.hpp": "c5e679f444f03ebc629d0d903be911ecaf7ddd05423a0db93dc14de1dcbbfd3b",
    "gce-v13-coin-pilot/coins.hpp": "2768cd6f51e46d910001e200915d57ec7db82b113f4abcb5e4c36c69bc0324da",
}
COINS = {"bundles": "gce-v13-coin-pilot", "residue": "gce-v13-coin-pilot",
         "frontier": "gce-v13-coin-live", "greedy": SIZE}
BOOTS = ("primary", "repeat")


def read(sources, name):
    path = "docs/durante/" + name
    if (sources / ".git").exists():
        return git(sources, path, paired_limits.AONOHAKO)
    return (sources / path).read_bytes()


def metadata(sources, panel):
    names = ["registration.json", "evidence/infrastructure.json"]
    if panel in (LOOP, SIZE):
        names += ["cases.json", "protocol.json"]
    elif panel != PATHS:
        names.append("plan.json")
        if panel != RANGE:
            names.append("evidence/request_hashes.json")
    raw = {key: read(sources, panel + "/" + key) for key in names}
    require(model.fingerprint({k: digest(v) for k, v in raw.items()}) == PINS[panel],
            "different deadline registration")
    return {k: model.decode_report(v) for k, v in raw.items()}


def cell(name, label, ms, request):
    return dict(cell=name + "/" + label, boundary=label, limit_ms=ms, request_sha256=request, trials=[])


def contest_cases(panel, docs):
    reg = docs["registration.json"]
    if panel == PATHS:
        plan, hashes = reg["plans"]["v13"], reg["requests"]["v13"]
    else:
        plan = docs["plan.json"]
        hashes = reg["requests"] if panel == RANGE else docs["evidence/request_hashes.json"]
    for name, c in plan["cases"].items():
        if c["split"] != ("new" if panel == NEW else "variant"):
            continue
        role = c["role"]
        if panel == NEW:
            source = PILOT + "inversions.cpp" if role in ("fast", "wrong") else NEW + "/alternatives.cpp"
            flags = "-DSOLUTION=" + dict(fast="2", wrong="4", bottom_up="1", reverse_bit="2")[role]
        else:
            source = panel.removesuffix("/v13") + "/variants.cpp"
            flags = (reg if panel == PATHS else plan["build"])["variants"][role]
        binary = reg["payload"][("v13/" if panel == PATHS else "") + c["binary"]]
        require(c["binary_sha256"] == binary and c["limits"]["ample"] == 30000, "different contest ELF or limit")
        labels = ("low", "high") if panel == NEW else ("contest",)
        limits = [cell(name, label, c["limits"].get(label), hashes[f"{name}/{label}/native"])
                  for label in ("ample", *labels)]
        yield name, dict(problem=c["problem"], solver=role, source=source,
                         defines=flags if isinstance(flags, list) else [flags], binary_sha256=binary,
                         stdin=c["stdin"], oracle=c["expected_stdout"], output=c["solver_stdout"]), limits


def coin_cases(panel, docs):
    reg, protocol = docs["registration.json"], docs["protocol.json"]
    for name in ([protocol["case"]] if panel == LOOP else protocol["sizes"]):
        c = docs["cases.json"][name]
        verified(c["stdin"].encode(), c["input_sha256"])
        verified(c["expected_stdout"].encode(), c["stdout_sha256"])
        for role in protocol["submissions"]:
            key = name + "/" + role
            limits = []
            for identity, sha in reg["request_sha256"].items():
                case, solver, ms, mode = json.loads(identity)
                if (case, solver) == (name, role):
                    require(mode in ("correct", "off-limit"), "unexpected coin control")
                    limits.append(cell(key, "ample" if ms == 1000 else str(ms), ms, sha))
            limits.sort(key=lambda c: -c["limit_ms"])
            require(limits[0]["boundary"] == "ample", "missing ample coin control")
            yield key, dict(problem="minimum-coins-pilot", solver=role, source=COINS[role] + "/" + role + ".cpp",
                            defines=[], binary_sha256=reg["payload"]["bin/" + role], stdin=c["stdin"],
                            oracle=c["expected_stdout"],
                            output=c["incorrect_stdout"] if role == "greedy" else c["expected_stdout"]), limits


def journal(sources, panel, docs, boot, seen):
    reg, host = docs["registration.json"], docs["evidence/infrastructure.json"][boot]
    base = panel + "/evidence/"
    prefix = "v13/" if panel == PATHS else ""
    coins = panel in (LOOP, SIZE)
    if coins:
        machine, group = host["platform"], "."
        raw = verified(read(sources, base + boot + ".tar.gz"), host["raw_sha256"])
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            place = model.decode_report(archive.extractfile("output/platform.json").read())
            records = archive.extractfile("output/trials.jsonl").read().splitlines()
            traces = list(map(json.loads, archive.extractfile("output/exec-trace.txt")))
        before, after = place["before"].split(), place["after"].split()
        require(host["exit"] == 0 and place["controller_sha256"] == reg["payload"]["controller"]
                and before[0] == after[0] == "cpu1" and before[8] == after[8], "different controller or CPU steal")
    else:
        machine, group = host, "v13" if panel == PATHS else "clock"

        def original(file):
            path = base + prefix + boot + "/" + file
            raw = read(sources, path) if file.endswith(".json") else gzip.decompress(read(sources, path + ".gz"))
            return verified(raw, host["files"][group + "/" + file])

        place = model.decode_report(original("platform.json"))
        records = original("trials.jsonl").splitlines()
        chunks = re.split(r"(?m)^# trial (\d+)\n", original("exec-trace.txt").decode())
        traces = [(int(i), raw.splitlines()) for i, raw in zip(chunks[1::2], chunks[2::2], strict=True)]
        require(host["guest_exit"] == 0 and len(records) == place["trials"] == host["groups"][group]
                and place["steal_ticks_before"] == place["steal_ticks_after"], "different native run")
    require(host["archive_sha256"] == reg["archive_sha256"] and machine["cpu_platform"] == "AMD Milan"
            and machine["machine_type"] == "n2d-standard-4" and machine["threads_per_core"] == 1
            and place["phase"] == boot and place["boot_sha256"] == host["boot_sha256"] not in seen
            and place["affinity"] == [1] and place["cpuset"] == place["siblings"] == "1"
            and place["plan_sha256"] == reg["payload"][prefix + "plan.json"]
            and len(records) == reg["expected_rows"][group], "different deadline host or plan")
    seen.add(place["boot_sha256"])
    for i, (raw, (ordinal, events)) in enumerate(zip(records, traces, strict=True)):
        trial = model.decode_report(raw)
        require(uint(ordinal, "ordinal") == i == uint(trial["index" if coins else "sequence"], "index"),
                "different trial order")
        if trial["arm" if coins else "kind"] != "native":
            continue
        calls = [(int(cpu), Path(path).name, pid) for cpu, path, pid in re.findall(
            r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)", "\n".join(events))
                 if Path(path).name in ("server", "Main", "drrun", "libdynamorio.so")]
        require(len(calls) == 2 and calls == [(1, "server", calls[0][2]), (1, "Main", calls[0][2])],
                "different native execution")
        if coins:
            name, solver, ms, _ = trial["cell"]
            request = json.dumps(trial["cell"], separators=(",", ":"))
            require(trial["endpoint"] == "native" and reg["request_sha256"][request] == trial["request_sha256"],
                    "different coin request")
            key, label = name + "/" + solver, "ample" if ms == 1000 else str(ms)
        else:
            key, label, ms = trial["case_id"], trial["boundary"], trial["time_ms"]
        yield key, label, ms, trial, i, digest(raw)


def receipt(response, stdout, row, ms, ample):
    source, ns, peak = observations.cpu_sample(response)
    require(source == "wait_rusage" and not response.get("stdout_truncated") and not response.get("stderr_truncated")
            and not any(k.startswith("work_measurement") for k in response), "not an ordinary native receipt")
    status, reason = response["status"], response["verdict_source"]
    limit = uint(ms, "deadline") * 1_000_000
    if status == contest.TLE:
        require(not ample and ns > limit and reason == ("cpu_time" if peak > limit else "cpu_time_final")
                and row["output"].startswith(stdout), "invalid native deadline timeout")
    else:
        expected = contest.AC if row["output"] == row["oracle"] else contest.WA
        require(status == expected and reason == "stdout" and uint(response["exit_code"], "exit") == 0
                and ns <= limit and stdout == row["output"], "invalid native completion")
    return dict(cpu_ns=ns, status=status, verdict_source=reason, stdout_sha256=digest(stdout.encode()))


def attach(sources, panel, docs, selected, seen):
    coins = panel in (LOOP, SIZE)
    for boot in BOOTS:
        for name, label, ms, trial, index, sha in journal(sources, panel, docs, boot, seen):
            if name not in selected:
                continue
            row, cells = selected[name]
            c = cells[label]
            if not coins:
                require(trial["binary_sha256"] == row["binary_sha256"] and trial["stdin_sha256"] == row["input_sha256"],
                        "wrong native executable or stdin")
            if c["limit_ms"] is None:
                # The two new inversion brackets were not known at registration.
                require(panel == NEW and boot == "primary" and label in ("low", "high"), "unexpected derived limit")
                c["limit_ms"] = ms
            require(c["limit_ms"] == ms and c["request_sha256"] == trial["request_sha256"],
                    "different deadline request")
            outcome = receipt(trial["result" if coins else "receipt"], trial["stdout"], row, ms, label == "ample")
            c["trials"].append(dict(outcome, boot=boot, index=index, trial_sha256=sha,
                                    rep=uint(trial["rep"], "rep") + int(coins)))
    for row, cells in selected.values():
        n = 5 if panel == NEW else 3
        for label, c in cells.items():
            count = n if label == "ample" else 3
            require([(t["boot"], t["rep"]) for t in c["trials"]]
                    == [(b, i + 1) for b in BOOTS for i in range(count)], "missing or reordered deadline receipt")
        samples = [t["cpu_ns"] for t in cells["ample"].pop("trials")]
        row.update(gce_samples_ns=samples[:n], peer_samples_ns=samples[n:])
        if panel == NEW:
            center = median(row["gce_samples_ns"])
            require(cells["low"]["limit_ms"] == max(1, 4 * center // 5_000_000)
                    and cells["high"]["limit_ms"] == -(-6 * center // 5_000_000), "wrong inversion bracket")


def disjoint(rows):
    prior = revision.read(contest.ARCHIVE)["rows"]
    require(contest.reference(prior) == contest.REFERENCE, "different judge transfer")
    for panel in (transfer_limits, paired_limits):
        records = revision.read(panel.ARCHIVE)["reference"]
        require(model.fingerprint(records) == panel.REFERENCE, "different earlier deadline panel")
        prior.extend(records)
    seen = {(r["binary_sha256"], r["input_sha256"]) for r in prior}
    for row in rows:
        pair = row["binary_sha256"], row["input_sha256"]
        limits = [c["limit_ms"] for c in (row["ample"], *row["limits"])]
        require(pair not in seen and len(set(limits)) == len(limits), "repeated solver/input or CPU limit")
        seen.add(pair)


def references(sources):
    require(sources is not None, "supply --sources with the Aonohako tree")
    for header, sha in HEADERS.items():
        verified(read(sources, header), sha)
    rows, boots, hashes = [], set(), {}
    for panel in PINS:
        docs = metadata(sources, panel)
        cases = coin_cases if panel in (LOOP, SIZE) else contest_cases
        selected = {}
        for key, spec, limits in cases(panel, docs):
            source = spec["source"]
            if source not in hashes:
                hashes[source] = digest(read(sources, source))
            row = dict(spec, case=panel + "/" + key, panel=panel, language="CPP20", source_sha256=hashes[source],
                       input_sha256=digest(spec["stdin"].encode()), expected_sha256=digest(spec["output"].encode()),
                       oracle_sha256=digest(spec["oracle"].encode()), ample=limits[0], limits=limits[1:])
            selected[key] = row, {c["boundary"]: c for c in limits}
            rows.append(row)
        attach(sources, panel, docs, selected, boots)
    disjoint(rows)
    require(model.fingerprint(rows) == REFERENCE, "different deadline references")
    return rows


def decisions(rows, estimates):
    """Vote once per distinct deadline, with AC and WA based on the registered completed output."""
    cells = []
    for row, ns in zip(rows, estimates, strict=True):
        completed = contest.AC if row["expected_sha256"] == row["oracle_sha256"] else contest.WA
        for c in row["limits"]:
            predicted = contest.TLE if ns > c["limit_ms"] * 1_000_000 else completed
            cells.append(dict(cell=c["cell"], limit_ms=c["limit_ms"], predicted=predicted, predicted_ns=ns,
                              native=Counter(t["status"] for t in c["trials"])))
    return cells


def comparisons(rows, estimates):
    return contest.totals(decisions(rows, estimates))


def request_sha(row, binary, ms):
    artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
    payload = dict(problem_id=row["problem"], lang="CPP20", binaries=[artifact],
                   stdin=row["stdin"], expected_stdout=row["oracle"])
    # The two families of guests serialized emit_logs on opposite sides of limits.
    limits = dict(time_ms=ms, wall_time_ms=60000, memory_mb=768, output_bytes=8 << 20)
    if row["panel"] in (LOOP, SIZE):
        payload.update(emit_logs=True, limits=limits)
    else:
        payload.update(limits=limits, emit_logs=True)
    return digest(json.dumps(payload).encode())


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different deadline holdout")
    opts = [] if args.libdir is None else ["-B" + str(args.libdir) + "/", "-L" + str(args.libdir)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def copy(name, sha):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(verified(read(args.sources, name), sha))
            return path

        for name, sha in HEADERS.items():
            copy(name, sha)
        binaries = {}
        for row in rows:
            key = row["binary_sha256"]
            if key not in binaries:
                source = copy(row["source"], row["source_sha256"])
                target = root / "Main"
                arch = [] if row["panel"] in (LOOP, SIZE) else ["-march=x86-64-v2"]
                subprocess.run(["g++", *opts, "-std=c++20", "-O2", "-static", "-s", *arch, "-Wl,--build-id=none",
                                *row["defines"], source, "-o", target], check=True)
                binaries[key] = verified(target.read_bytes(), key)
            elf = binaries[key]
            require(all(request_sha(row, elf, c["limit_ms"]) == c["request_sha256"]
                        for c in (row["ample"], *row["limits"])), "different deadline request")
            verified(row["oracle"].encode(), row["oracle_sha256"])
            verified(row["output"].encode(), row["expected_sha256"])
            yield row, elf, verified(row["stdin"].encode(), row["input_sha256"])
