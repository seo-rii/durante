"""Price queue and initialization work with two sites of the registered executable."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile

from experiments.contest_loop_clock.guest import parse_histogram
from experiments.contest_loop_clock.score import checked
from experiments.frontier_short_clock.score import FRONTIER_ELF, SITE

PREVIOUS = Path(__file__).resolve().parent.parent / "frontier_short_clock"
REGISTRATION = "36a206d7610d3d89abffead1476ff3066a469f33da3539d322369146632c379f"
PRIMARY_RAW = "e035d38c153d05c9a9f753e15fd178dbb6f4e7288488b809127a67e21ace2c4c"
RESULTS = "0a8a8a723898b4709e583db88deb160beb1043dd5fb3a7bd4067919124e6c091"
CONTROLS = ("anchor-tiny-direct", "frontier-direct-x1", "frontier-direct-x8",
            "frontier-direct-x32", "anchor-large-direct")
MODELS = ("historical_hot", "calibrated_hot_allocation", "fill_interpolation", "allocation_interpolation")


def site_median(profiles, site):
    return median(p.get(site, 0) for p in profiles)


def select_fill_site(small, large):
    sites = set().union(*small, *large) - {SITE}
    growth = {s: site_median(large, s) - site_median(small, s) for s in sites}
    increasing = [s for s in growth if growth[s] > 0]
    if not increasing:
        raise ValueError("no non-queue site increased between calibration controls")
    return min(increasing, key=lambda s: (-growth[s], int(s)))


def calibration():
    reg = checked(PREVIOUS / "registration.json", REGISTRATION)
    results = checked(PREVIOUS / "results.json", RESULTS)["primary"]
    elf, = [f["sha256"] for f in reg["files"] if f["file"] == "bin/frontier"]
    assert elf == results["executable_sha256"] == FRONTIER_ELF and results["site"] == int(SITE)
    cells = {r["case"]: r for r in results["cells"] + results["calibration_cells"]}
    hashes = {r["case"]: r["input_sha256"] for r in reg["cases"]}
    archive = PREVIOUS / "evidence/primary/guest.tar.gz"
    assert sha256(archive.read_bytes()).hexdigest() == PRIMARY_RAW
    profiles = defaultdict(list)
    times = defaultdict(list)
    with tarfile.open(archive) as src:
        for trial in map(json.loads, src.extractfile("output/trials.jsonl")):
            name = trial["graph"]
            if name not in CONTROLS:
                continue
            assert trial["solver"] == "frontier" and trial["stdout_sha256"] == reg["expected"][name]
            if trial["mode"] == "native":
                assert trial["cpu_ns"] == 1000 * (trial["user_us"] + trial["system_us"])
                times[name].append(trial["cpu_ns"])
            else:
                assert trial["mode"] == "histogram"
                raw = src.extractfile(f'output/t{trial["index"]:03d}/histogram.json').read()
                assert sha256(raw).hexdigest() == trial["histogram_sha256"]
                profiles[name].append(parse_histogram(raw, trial["pid"]))
    fill = select_fill_site(profiles["frontier-direct-x1"], profiles["frontier-direct-x32"])
    price = results["prices"]["shared_offset_hot"]["ns_per_visit"]
    knots = []
    for name in CONTROLS:
        c = cells[name]
        assert len(times[name]) == 9 and len(profiles[name]) == 2 and c["input_sha256"] == hashes[name]
        visits = site_median(profiles[name], SITE)
        native = median(times[name])
        assert visits == c["hottest_site_visits"] and native == c["median_native_ns"]
        knots.append(dict(case=name, input_sha256=hashes[name], queue_visits=visits, median_native_ns=native,
                          fill_visits=site_median(profiles[name], fill), allocation_bytes=c["allocation_bytes"],
                          startup_ns=native - price * visits))
    for left, right in zip(knots, knots[1:]):
        if any(right[k] <= left[k] for k in ("fill_visits", "allocation_bytes", "startup_ns")):
            raise ValueError("historical knots must increase in work and startup time")
    return dict(fill_site=fill, queue_site=SITE, ns_per_queue_visit=price, knots=knots,
                comparators={m: results["prices"][m] for m in MODELS[:2]},
                prior_input_hashes=sorted(hashes.values()))


def interpolate(knots, feature, value):
    if value < knots[0][feature] or value > knots[-1][feature]:
        return None
    for left, right in zip(knots, knots[1:]):
        if value <= right[feature]:
            position = (value - left[feature]) / (right[feature] - left[feature])
            return left["startup_ns"] + position * (right["startup_ns"] - left["startup_ns"])


def forecast(model, queue, fill, size):
    predictions = {
        name: p["offset_ns"] + p["ns_per_visit"] * queue + p["ns_per_allocated_byte"] * size
        for name, p in model["comparators"].items()
    }
    for name, feature, value in (("fill_interpolation", "fill_visits", fill),
                                 ("allocation_interpolation", "allocation_bytes", size)):
        startup = interpolate(model["knots"], feature, value)
        predictions[name] = None if startup is None else startup + model["ns_per_queue_visit"] * queue
    return predictions


def summarize(cells):
    report = {}
    for name in MODELS:
        errors = [abs(r["signed_relative_error"][name]) for r in cells if r["forecast_ns"][name] is not None]
        report[name] = dict(cases=len(cells), priced=len(errors), within_20_percent=sum(e <= .2 for e in errors),
                            median_absolute_relative_error=median(errors) if errors else None,
                            maximum_absolute_relative_error=max(errors) if errors else None)
    return report


def score(rows, cases):
    model = calibration()
    digests = {r["input_sha256"] for r in cases}
    assert len(cases) == len(digests) == 12 and not digests.intersection(model["prior_input_hashes"])
    grouped = defaultdict(list)
    for row in rows:
        assert row["solver"] == "frontier"
        grouped[row["graph"]].append(row)
    cells = []
    for case in cases:
        name, size = case["case"], case["target"] + 1
        by_mode = defaultdict(list)
        for row in grouped.pop(name):
            assert row["stdout_sha256"] == case["stdout_sha256"] and row["cpu_ns"] > 0
            by_mode[row["mode"]].append(row)
        assert set(by_mode) == {"native", "histogram"}
        for mode, n in (("native", 9), ("histogram", 2)):
            by_mode[mode].sort(key=lambda r: r["rep"])
            assert [r["rep"] for r in by_mode[mode]] == list(range(n))
        times = [r["cpu_ns"] for r in by_mode["native"]]
        profiles = [r["sites"] for r in by_mode["histogram"]]
        queue = site_median(profiles, SITE)
        fill = site_median(profiles, model["fill_site"])
        predictions = forecast(model, queue, fill, size)
        actual = median(times)
        cells.append(dict(case=name, family=case["family"], scale=case["scale"], input_sha256=case["input_sha256"],
                          allocation_bytes=size, queue_visits=queue, fill_visits=fill, median_native_ns=actual,
                          native_ns=times, forecast_ns=predictions, identical_histograms=profiles[0] == profiles[1],
                          histogram_cpu_ns=[r["cpu_ns"] for r in by_mode["histogram"]],
                          signed_relative_error={k: None if v is None else v/actual - 1 for k, v in predictions.items()}))
    assert not grouped
    families = {r["family"] for r in cells}
    return dict(model=model, cells=cells, overall=summarize(cells),
                by_family={f: summarize([r for r in cells if r["family"] == f]) for f in sorted(families)})
