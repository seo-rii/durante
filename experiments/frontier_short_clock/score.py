"""Estimate a registered breadth-first submission's CPU from branch visits and visited-array length."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile

from experiments.contest_coin_transfer.corpus import cases as old_inputs
from experiments.contest_loop_clock.guest import parse_histogram
from experiments.contest_loop_clock.score import STUDIES, checked
from experiments.contest_shape_clock.ladder import fit_affine_features
from experiments.contest_shape_clock.score import summarize

STUDIES_DIR = Path(__file__).resolve().parent.parent
LOOP_REG_SHA = "1321ef94261089a84d48466fae4024ce5e23829ef68d30fa22288bbfea47873b"
LOOP_RESULTS_SHA = "9d4156fbdf320cb0e99a53b51171b87eb06f74dfe154be90acf6a19f2aa74e6d"
LOOP_PRIMARY_SHA = "76e3492a5ac38dfa9d98f3d7e09aeaf5078a861d1ffdc68c2ec7b2460ebe889f"
FRONTIER_ELF = "24db172a314ab5eca56f2a5251cd44314ec805fd4f51b170fe7d9f0a48753ede"
SITE = "16013"


def historical_panel():
    coin, loop = (STUDIES_DIR / name for name in ("contest_coin_transfer", "contest_loop_clock"))
    results_sha, reg_sha = STUDIES["contest_coin_transfer"]
    original = checked(coin / "registration.json", reg_sha)
    later = checked(loop / "registration.json", LOOP_REG_SHA)
    registered = {}
    for plan in (original, later):
        elf, = [f["sha256"] for f in plan["files"] if f["file"] == "bin/frontier"]
        assert elf == FRONTIER_ELF
        for row in plan["cases"]:
            if row["solver"] != "frontier" or row.get("split", "history") != "history":
                continue
            key = row["case"]
            pair = row["input_sha256"], row["stdout_sha256"]
            assert registered.setdefault(key, pair) == pair
    old = checked(coin / "results.json", results_sha)["primary"]
    base = old["model"]["global_fit"]["offset_ns"]
    model = checked(loop / "results.json", LOOP_RESULTS_SHA)["primary"]["historical_models"]["frontier"]
    assert model["hottest"] == SITE and model["training_cases"] == 4
    times = {r["case"]: r["median_native_ns"] for r in old["cells"] if r["solver"] == "frontier"}
    inputs = old_inputs()
    assert inputs.keys() == times.keys() == registered.keys() and len(times) == 4
    data = []
    raw = loop / "evidence/primary/guest.tar.gz"
    assert sha256(raw.read_bytes()).hexdigest() == LOOP_PRIMARY_SHA
    with tarfile.open(raw) as source:
        for trial in map(json.loads, source.extractfile("output/trials.jsonl")):
            name = trial["graph"]
            if trial["solver"] != "frontier" or name not in times:
                continue
            assert trial["mode"] == "histogram" and trial["rep"] == 0
            report = source.extractfile(f"output/t{trial['index']:03d}/histogram.json").read()
            assert sha256(report).hexdigest() == trial["histogram_sha256"]
            visits = parse_histogram(report, trial["pid"])[SITE]
            stdin = inputs[name]["stdin"]
            in_hash, out_hash = registered[name]
            assert sha256(stdin.encode()).hexdigest() == in_hash
            assert sha256(inputs[name]["expected_stdout"].encode()).hexdigest() == trial["stdout_sha256"] == out_hash
            data.append(dict(case=name, input_sha256=in_hash, median_native_ns=times[name], hottest_site_visits=visits,
                             allocation_bytes=int(stdin.split()[0]) + 1))
    assert {r["case"] for r in data} == set(times) and len(data) == 4
    return data, base, model["prices"]["binary_hot"]


def fit_models(historical, base, published, anchors):
    def fit(data, allocation, offset=None):
        rows = [(r["median_native_ns"], r["hottest_site_visits"], r["allocation_bytes"]) for r in data]
        if not allocation:
            rows = [r[:2] for r in rows]
        offset, visits, *size = fit_affine_features(rows, fixed_offset=offset)
        return dict(offset_ns=offset, ns_per_visit=visits, ns_per_allocated_byte=size[0] if size else 0.0)

    frozen = fit(historical, False)
    assert [frozen["offset_ns"], frozen["ns_per_visit"]] == published
    combined = historical + anchors
    return dict(historical_hot=frozen, shared_offset_hot=fit(historical, False, base),
                shared_offset_hot_allocation=fit(historical, True, base),
                calibrated_hot=fit(combined, False), calibrated_hot_allocation=fit(combined, True))


def score(rows, cases):
    historical, base, published = historical_panel()
    grouped = defaultdict(list)
    for row in rows:
        assert row["solver"] == "frontier"
        grouped[row["graph"]].append(row)
    assert Counter(c["split"] for c in cases) == {"calibration": 4, "holdout": 12}
    digests = {c["input_sha256"] for c in cases}
    assert len(digests) == len(cases) and not digests.intersection(r["input_sha256"] for r in historical)
    anchors, cells = [], []
    for case in cases:
        trials = grouped.pop(case["case"])
        by_mode = defaultdict(list)
        for r in trials:
            assert r["stdout_sha256"] == case["stdout_sha256"] and r["cpu_ns"] > 0
            by_mode[r["mode"]].append(r)
        assert set(by_mode) == {"native", "histogram"}
        for mode, n in (("native", 9), ("histogram", 2)):
            by_mode[mode].sort(key=lambda r: r["rep"])
            assert [r["rep"] for r in by_mode[mode]] == list(range(n))
        profile = by_mode["histogram"]
        counts = [r["sites"].get(SITE, 0) for r in profile]
        times = [r["cpu_ns"] for r in by_mode["native"]]
        record = dict(case=case["case"], scale=case["scale"], family=case["family"], input_sha256=case["input_sha256"], allocation_bytes=case["target"] + 1,
                      native_ns=times, median_native_ns=median(times), hottest_site_visits=median(counts),
                      site_samples=counts, histogram_cpu_ns=[r["cpu_ns"] for r in profile],
                      identical_histograms=profile[0]["sites"] == profile[1]["sites"])
        (anchors if case["split"] == "calibration" else cells).append(record)
    assert not grouped
    prices = fit_models(historical, base, published, anchors)
    for cell in cells:
        forecasts = {k: m["offset_ns"] + m["ns_per_visit"] * cell["hottest_site_visits"]
                     + m["ns_per_allocated_byte"] * cell["allocation_bytes"] for k, m in prices.items()}
        cell["forecast_ns"] = forecasts
        cell["signed_relative_error"] = {k: x / cell["median_native_ns"] - 1 for k, x in forecasts.items()}
    families = defaultdict(list)
    for cell in cells:
        families[cell["family"]].append(cell)
    changes = {}
    for name, group in families.items():
        small, middle, large = sorted(group, key=lambda r: r["scale"])
        assert [c["scale"] for c in (small, middle, large)] == [1, 8, 32]
        changes[name] = dict(site_visits_equal=len({r["hottest_site_visits"] for r in group}) == 1,
                             native_change_ns=large["median_native_ns"] - small["median_native_ns"],
                             forecast_change_ns={k: large["forecast_ns"][k] - small["forecast_ns"][k] for k in prices})
    return dict(executable_sha256=FRONTIER_ELF, site=int(SITE), historical_cells=historical, calibration_cells=anchors,
                prices=prices, cells=cells, overall=summarize(cells), scale_1_to_32=changes)
