"""Rebuild the cost comparison from the complete target counters and CPU receipts."""
import argparse
import json
import sys
import tarfile
from pathlib import Path
from statistics import median

from paired import schedule, summarize
from prepare import HERE, PRIOR, digest

sys.path.insert(0, str(PRIOR))
from replay import reader
from study import counters, encoded


FREEZE = "98b9b51faade246bbee581866a11f5040c3d8617"
COUNTERS = ("instructions", "rep_bytes", "rep_entries", "unsupported_rep_entries", "signals_observed",
            "rep_breakdown", "latency_bound", "memory_operand_bytes")


def terminal(report):
    # The original corpus has one process and one image. Check all three scopes.
    layers = [report, *report["processes"], *report["segments"]]
    assert len(layers) == 3 and layers[1]["images"] == 1 and layers[2]["threads"] == 1
    values = [{k: layer[k] for k in COUNTERS if k in layer} for layer in layers]
    assert values[0] == values[1] == values[2]
    return values[0]


def previous():
    evidence = PRIOR / "evidence"
    path = evidence / "guest.tar.gz"
    receipt = json.loads((evidence / "cloud.json").read_bytes())["raw"]
    assert digest(path.read_bytes()) == receipt["remote_sha256"] == receipt["local_sha256"]
    with tarfile.open(path) as archive:
        rows = [json.loads(line) for line in archive.extractfile("output/trials.jsonl")]
    stdout = {}
    features = {}
    for row in rows:
        key = row["graph"], row["solver"], row["mode"]
        assert stdout.setdefault(row["graph"], row["stdout_sha256"]) == row["stdout_sha256"]
        if "features" in row:
            features.setdefault(key, []).append(row["features"])
    return stdout, features


def qualified_rows(folder, expected_freeze, order, stdout, payload=None, *, evidence_dir=None, extra_readers=None,
                   expected_host=(1, "n2d-standard-4", "AMD Milan")):
    reg_raw = (folder / "registration.json").read_bytes()
    reg = json.loads(reg_raw)
    files = {r["file"]: r["sha256"] for r in reg["files"]}
    if payload is not None:
        assert digest(payload.read_bytes()) == reg["archive_sha256"]
        with tarfile.open(payload) as archive:
            assert {m.name: digest(archive.extractfile(m).read()) for m in archive if m.isfile()} == files

    evidence = folder / "evidence" if evidence_dir is None else evidence_dir
    cloud = json.loads((evidence / "cloud.json").read_bytes())
    identity, raw = cloud["platform"], cloud["raw"]
    freeze = cloud["registration"]["commit"]
    assert freeze == expected_freeze == cloud["registration"]["remote_head"] == cloud["attempt"]["commit"]
    assert cloud["registration"]["registration_sha256"] == digest(reg_raw)
    assert reg["archive_sha256"] == cloud["registration"]["payload_sha256"] == cloud["attempt"]["payload_sha256"]
    assert cloud["registration"]["rows"] == raw["rows"] == len(order)
    assert (identity["threads_per_core"], identity["machine_type"], identity["cpu_platform"]) == expected_host
    assert identity["disk_auto_delete"] and not (identity["external_ip"] or identity["service_account"])
    assert cloud["guest_exit"]["returncode"] == 0 and cloud["cleanup"]["key_removed"]
    clean = cloud["independent_cleanup"]
    assert clean["name"] == cloud["attempt"]["name"] and clean["key_absent"]
    assert clean["instances"] == clean["disks"] == cloud["cleanup"]["instance_http"] == cloud["cleanup"]["boot_disk_http"] == 404
    path = evidence / "guest.tar.gz"
    assert digest(path.read_bytes()) == raw["remote_sha256"] == raw["local_sha256"]
    parser = reader(files["reader.py"], reg["reference_commit"])
    with tarfile.open(path) as archive:
        entries = archive.getmembers()
        assert len(entries) == len({m.name for m in entries})
        names = {m.name for m in entries if m.isfile()}

        def read(name):
            return archive.extractfile("output/" + name).read()

        platform = json.loads(read("platform.json"))
        assert platform["affinity"] == [1] and platform["siblings"] == "1" and platform["boot_sha256"] == raw["boot_sha256"]
        rows = [json.loads(line) for line in read("trials.jsonl").splitlines()]
        assert len(rows) == len(order)
        expect = {"output/platform.json", "output/trials.jsonl"}
        last = 0
        for i, (r, cell) in enumerate(zip(rows, order)):
            assert r["index"] == i and tuple(r[k] for k in ("graph", "solver", "rep", "mode", "arm")) == cell
            graph, _, _, mode, _ = cell
            assert last <= r["start_ns"] < r["end_ns"]
            last = r["end_ns"]
            assert r["cpu_ns"] == 1000 * (r["user_us"] + r["system_us"]) > 0
            assert min(r["user_us"], r["system_us"]) >= 0 and r["stdout_sha256"] == stdout[graph]
            if mode == "native":
                assert "features" not in r
                continue
            if extra_readers and mode in extra_readers:
                added = extra_readers[mode](r, read)
                expect.update("output/" + name for name in added)
                continue
            pid = r["pid"]
            rec = f"t{i:03d}/records/process-{pid}.jsonl"
            live = f"t{i:03d}/live.bin"
            expect.update(("output/" + rec, "output/" + live))
            report = parser.aggregate({pid: parser.parse_records(pid, read(rec))}, pid)
            assert counters(report, mode, read(live)) == r["features"]
            r["terminal"] = terminal(report)
        assert names == expect, names ^ expect
    return rows


def replay(payload=None, *, folder=HERE, expected_freeze=FREEZE):
    reg_raw = (folder / "registration.json").read_bytes()
    reg = json.loads(reg_raw)
    files = {r["file"]: r["sha256"] for r in reg["files"]}
    prior = json.loads((PRIOR / "registration.json").read_bytes())
    assert reg["parent_payload_sha256"] == prior["archive_sha256"]
    expected = {r["file"]: r["sha256"] for r in prior["files"]}
    expected["prior_guest.py"] = expected.pop("guest.py")
    del expected["runtime/lib/libdurante.so"]
    for name in ("guest.py", "paired.py"):
        expected[name] = digest((HERE / name).read_bytes())
    assert {k: v for k, v in files.items() if k not in ("client-a/lib/libdurante.so", "client-b/lib/libdurante.so")} == expected
    assert files["client-a/lib/libdurante.so"] != files["client-b/lib/libdurante.so"]
    stdout, history = previous()
    order = schedule()
    assert len(order) == 104
    rows = qualified_rows(folder, expected_freeze, order, stdout, payload)
    matches = {}
    comparisons = {}
    historical_deltas = {}
    for row in rows:
        if row["mode"] == "native":
            continue
        graph, solver, mode, arm = (row[k] for k in ("graph", "solver", "mode", "arm"))
        past = history[graph, solver, mode]
        if arm == "reference":
            for counter, value in row["features"].items():
                old = median(v[counter] for v in past)
                historical_deltas.setdefault(mode, {}).setdefault(counter, []).append(value - old)
        key = f"{arm}/{mode}"
        matches[key] = matches.get(key, 0) + int(row["features"] in past)
        comparisons[key] = comparisons.get(key, 0) + 1
    ranges = {mode: {k: [min(v), max(v)] for k, v in counters_.items()} for mode, counters_ in historical_deltas.items()}
    return dict(summarize(rows), exact_matches_with_prior_guest=matches, comparisons_with_prior_guest=comparisons,
                reference_minus_prior_median_ranges=ranges)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    score = encoded(replay(args.payload))
    output = HERE / "results.json"
    if args.write:
        output.write_bytes(score)
    else:
        assert output.read_bytes() == score
    print("Verified 104 trials and 80 complete terminal/live reports on the registered CPU.")
