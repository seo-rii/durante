"""Verify the 92 direct diagnostic measurements and report their common CPU time estimates."""

from fractions import Fraction
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median
import tarfile
from tempfile import TemporaryDirectory

import fit
import hybrid

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def verified_trials(refs, evidence):
    for name, checksum in read(evidence / "sha256.json").items():
        assert sha256((evidence / name).read_bytes()).hexdigest() == checksum
    identity = read(evidence / "identity.json")
    platform = read(evidence / "platform.json")
    assert identity["affinity"] == [1] and identity["siblings"] == "1" and identity["model"] == "AMD EPYC 7B13"
    assert platform["threads_per_core"] == 1 and platform["cpu_platform"] == "AMD Milan"
    assert platform["machine_type"] == "n2d-standard-4" and not platform["external_ip"]
    assert not platform["service_account"] and platform["disk_auto_delete"]
    deletion = read(evidence / "independent-deletion.json")
    assert deletion["results"] == {"instances": 404, "disks": 404} and deletion["private_key_removed"]
    assert all(deletion[k] == platform[k] for k in ("name", "instance_id", "disk_id"))
    protocol = (evidence / "protocol.json").read_bytes()
    assert sha256(protocol).hexdigest() == platform["registration_sha256"]
    binding = read(evidence / "run-binding.json")
    assert binding["client_sha256"] == "a7098cd6b5fa0da85ca1ef5659a1a0af61191e3aefcad8b09b18ab6ad8933c99"
    assert binding["drrun_sha256"] == "0d059cb874edc7cfea3036c65dc975c1b0504464182980036a062df7d9bc206b"
    ordered = [json.loads(line) for line in (evidence / "trials.jsonl").read_bytes().splitlines()]
    assert len(ordered) == 92 and [r["request_sha256"] for r in ordered] == binding["inputs"]
    assert [r["request_sha256"] for r in json.loads(protocol)["enrolled"]] == binding["inputs"]
    assert set(binding["inputs"]) == {r["request_sha256"] for r in refs.values()}
    # The collector is the exact source used on the measured VM.
    source = evidence / "collect.py"
    assert sha256(source.read_bytes()).hexdigest() == "c6819e11e3c2e7fb73f0c90564d36fec96b9d23b2a0b5e147e6bb8815682fe0a"
    spec = importlib.util.spec_from_file_location("archived_durante_collector", source)
    collector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collector)
    out = {}
    with tarfile.open(evidence / "lifecycle.tar.gz", "r:gz") as archive, TemporaryDirectory() as tmp:
        for row in ordered:
            cohort, name = row["cohort"], row["case"]
            key = ("short" if cohort == "seed4" else cohort) + "/" + name
            assert key in refs and key not in out
            ref = refs[key]
            for k in ("language", "request_sha256", "input_sha256", "expected_sha256"):
                assert row[k] == ref[k]
            assert row["elf_sha256"] == ref["artifact_digests"]["Main"]
            prefix = f"cases/{cohort}/{name}/"
            raw = archive.extractfile(prefix + "aggregate.json").read()
            assert sha256(raw).hexdigest() == row["aggregate_sha256"]
            directory = Path(tmp) / str(len(out))
            directory.mkdir()
            records = prefix + "records/"
            for member in archive.getmembers():
                if member.isfile() and member.name.startswith(records):
                    leaf = member.name[len(records):]
                    assert leaf and Path(leaf).name == leaf and leaf.endswith(".jsonl")
                    (directory / leaf).write_bytes(archive.extractfile(member).read())
            actual = collector.collect(directory, row["root_pid"])
            assert actual == json.loads(raw)
            assert row["oracle_match"] == (row["stdout_sha256"] == ref["expected_sha256"])
            valid = (row["returncode"] == 0 and row["oracle_match"] and actual.get("valid") and
                     actual.get("complete") and actual.get("latency_bound") and actual.get("memory_operand_bytes"))
            assert row["complete"] == bool(valid)
            measured = None
            if row["complete"]:
                assert row["oracle_match"] and row["stdout_sha256"] == ref["expected_sha256"] and row["returncode"] == 0
                assert not row["timed_out"] and actual["valid"] and actual["complete"]
                assert actual["cpuid_profile"] == "x86-64-v2" and actual["rep_bytes_enabled"]
                assert actual["instructions"] == row["instructions"]
                assert actual["latency_bound"] == {"version": 1, "cycles_x16": row["latency_x16"]}
                assert actual["memory_operand_bytes"] == {"version": 1, "bytes": row["memory_bytes"]}
                measured = {k: row[k] for k in ("instructions", "latency_x16", "memory_bytes")}
            out[key] = dict(counters=measured, complete=row["complete"], timed_out=row["timed_out"],
                            cpu_ns=row["instrumented_user_ns"] + row["instrumented_system_ns"],
                            wall_ns=row["elapsed_ns"])
    assert set(out) == set(refs)
    return out


def frozen_pilot(refs, keys):
    receipt = (HERE / "pilot/trials.jsonl").read_bytes()
    freeze = read(HERE / "pilot/prices.json")
    assert sha256(receipt).hexdigest() == freeze["pilot_sha256"]
    rows = {}
    for line in receipt.splitlines():
        row = json.loads(line)
        key = "pilot/" + row["case"]
        ref = refs[key]
        assert key not in rows and row["cohort"] == "pilot" and row["complete"]
        assert row["oracle_match"] and row["returncode"] == 0 and not row["timed_out"]
        assert row["request_sha256"] == ref["request_sha256"] and row["stdout_sha256"] == ref["expected_sha256"]
        rows[key] = row
    assert set(rows) == set(keys) and len(rows) == freeze["enrolled"] == freeze["measured"]
    return rows, freeze["clocks"]


def summarize(groups, prices, refs):
    result = {}
    for group, keys in groups.items():
        errors = {k: prices[k] / median(refs[k]["ordinary_ns"]) - 1 for k in keys if k in prices}
        passes = sum(abs(e) <= Fraction(3, 10) for e in errors.values())
        # Give each estimate its most favorable reference anywhere in the seven-run range.
        compatible = sum(Fraction(7, 10)*min(refs[k]["ordinary_ns"]) <= prices[k] <=
                         Fraction(13, 10)*max(refs[k]["ordinary_ns"]) for k in errors)
        worst = max(errors, key=lambda k: abs(errors[k])) if errors else None
        result[group] = dict(enrolled=len(keys), completed=len(errors), passed=passes, compatible_with_reference_range=compatible, worst=worst,
                             worst_signed_error_pct=float(100*errors[worst]) if worst else None)
    return result


def replay():
    refs = read(HERE / "references.json")
    startups = {k: Fraction(*v) for k, v in read(HERE / "startup_prices.json").items()}
    assert set(startups) == set(refs) and len(refs) == 92
    trials = verified_trials(refs, HERE / "evidence")
    good = {k: t["counters"] for k, t in trials.items() if t["complete"]}
    groups = {g: sorted(k for k in refs if k.startswith(g + "/")) for g in ("pilot", "mixed", "short")}
    groups["all"] = sorted(refs)
    pilot, frozen_clocks = frozen_pilot(refs, groups["pilot"])
    models = {}
    direct = None
    pilot_direct = None
    for training, rows in (("pilot", pilot), ("all_completed", good)):
        if not rows:
            continue
        for method, x, y in (("instructions", "instructions", None), ("latency", "latency_x16", None),
                             ("latency_memory", "latency_x16", "memory_bytes")):
            radius, a, b = fit.fit((row[x], row[y] if y else 0, median(refs[k]["ordinary_ns"]))
                                   for k, row in sorted(rows.items()))
            if training == "pilot":
                frozen = frozen_clocks[method]
                assert [list(v.as_integer_ratio()) for v in (radius, a, b)] == [
                    frozen[key] for key in ("optimum_radius", "alpha", "beta")]
            prices = {k: a*r[x] + (b*r[y] if y else 0) for k, r in good.items()}
            models[training + "_" + method] = dict(rates=[a.as_integer_ratio(), b.as_integer_ratio()],
                                                   fitting_radius=radius.as_integer_ratio(),
                                                   cohorts=summarize(groups, prices, refs),
                                                   estimates_ns={k:v.as_integer_ratio() for k,v in prices.items()})
            if training == "pilot" and method == "latency_memory":
                direct = prices
                pilot_direct = {k: a*r[x] + b*r[y] for k, r in pilot.items()}
        radius, a, b = fit.overlapped((row["latency_x16"], row["memory_bytes"], median(refs[k]["ordinary_ns"]))
                                      for k, row in sorted(rows.items()))
        overlapped = {k: max(a * r["latency_x16"], b * r["memory_bytes"]) for k, r in good.items()}
        models[training + "_overlapped"] = dict(rates=[a.as_integer_ratio(), b.as_integer_ratio()],
                                                fitting_radius=radius.as_integer_ratio(),
                                                cohorts=summarize(groups, overlapped, refs),
                                                estimates_ns={k:v.as_integer_ratio() for k,v in overlapped.items()})
    if direct is not None and all(k in direct for k in groups["short"]):
        calibration = {**pilot_direct, **{k: direct[k] for k in groups["short"]}}
        radius, weight = hybrid.fit((startups[k], value, median(refs[k]["ordinary_ns"]))
                                    for k, value in sorted(calibration.items()))
        prices = {k: hybrid.price(startups[k], v, weight) for k, v in direct.items()}
        models["hybrid"] = dict(weight=weight.as_integer_ratio(), fitting_radius=radius.as_integer_ratio(),
                                cohorts=summarize(groups, prices, refs),
                                estimates_ns={k:v.as_integer_ratio() for k,v in prices.items()})
    overhead = {}
    for group, keys in groups.items():
        costs = [Fraction(trials[k]["cpu_ns"], median(refs[k]["ordinary_ns"])) for k in keys if k in good]
        overhead[group] = dict(complete=len(costs), enrolled=len(keys),
                               median_instrumented_to_ordinary_cpu=float(median(costs)) if costs else None)
    return dict(complete=len(good), enrolled=len(refs), overhead=overhead, models=models, trials=trials)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
