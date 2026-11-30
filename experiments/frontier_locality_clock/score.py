"""Test whether a visited-load locality counter adds timing information at fixed queue work."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile

from experiments.contest_loop_clock.guest import parse_histogram
from experiments.contest_loop_clock.score import checked
from experiments.contest_shape_clock.ladder import nonnegative_prices
from experiments.frontier_fill_clock import score as fill_clock

HERE = Path(__file__).resolve().parent
ELIGIBLE = "16027"  # Branch testing the result of the byte load at 16024.
HISTORY = {
    "frontier_short_clock": (16, fill_clock.REGISTRATION, fill_clock.PRIMARY_RAW),
    "frontier_fill_clock": (12, "f79a86b57b904d695d24048e90b4e1771546bd6d0b1ac7a1cbc3780c140bef0f",
                            "3ece6ff805b4e03fb29c2c21ba0791bc444687c4825a25aa4eedfa798ab41176"),
}
FEATURE_SHA = "e3cbac362f96be06e2ec71b4ad53f2de50ad75d118768a0c0e6d880701598284"
CLIENT_SHA = "20fd09120e824684fa1d9486b92597538f03c9238f95938061c0ddb99aa811ec"
FEATURES = {"refit_queue": ("queue",), "bounds_rejections": ("queue", "rejections"),
            "visited_misses": ("queue", "misses")}
PREDICTIONS_SHA = "8e6a48934e9a9448529a5b227e18d88a948edc98bf8772e7f6899550da2982d6"
BASELINE = "fill_interpolation"
MODELS = (BASELINE, *FEATURES)


def historical_cells(fill):
    features = checked(HERE / "historical.json", FEATURE_SHA)
    assert features["client_sha256"] == CLIENT_SHA and features["executable_sha256"] == fill_clock.FRONTIER_ELF
    cells = []
    for name, (count, reg_sha, archive_sha) in HISTORY.items():
        folder = HERE.parent / name
        reg = checked(folder / "registration.json", reg_sha)
        assert [r["sha256"] for r in reg["files"] if r["file"] == "bin/frontier"] == [fill_clock.FRONTIER_ELF]
        indexed = {c["case"]: c for c in features["panels"][name]}
        inputs = {c["case"]: c["input_sha256"] for c in reg["cases"]}
        assert len(inputs) == len(indexed) == count and inputs.keys() == indexed.keys()
        native, profiles = defaultdict(dict), defaultdict(dict)
        archive = folder / "evidence/primary/guest.tar.gz"
        assert sha256(archive.read_bytes()).hexdigest() == archive_sha
        with tarfile.open(archive) as src:
            for row in map(json.loads, src.extractfile("output/trials.jsonl")):
                case, rep = row["graph"], row["rep"]
                assert row["solver"] == "frontier" and row["stdout_sha256"] == reg["expected"][case]
                if row["mode"] == "native":
                    assert row["cpu_ns"] == (row["user_us"] + row["system_us"]) * 1000 and rep not in native[case]
                    native[case][rep] = row["cpu_ns"]
                else:
                    assert row["mode"] == "histogram" and rep not in profiles[case]
                    raw = src.extractfile(f'output/t{row["index"]:03d}/histogram.json').read()
                    assert sha256(raw).hexdigest() == row["histogram_sha256"]
                    profiles[case][rep] = parse_histogram(raw, row["pid"])
        for case, feat in sorted(indexed.items()):
            assert native[case].keys() == set(range(9)) and profiles[case].keys() == {0, 1}
            assert feat["input_sha256"] == inputs[case] and feat["stdout_sha256"] == reg["expected"][case]
            q, f, reads = features_from_profiles(profiles[case].values(), fill)
            assert reads == feat["reads"] and 0 <= feat["misses"] <= reads <= q
            startup = fill_clock.interpolate(fill["knots"], "fill_visits", f)
            assert startup is not None
            cells.append(dict(case=case, input_sha256=inputs[case], queue=q, rejections=q-reads, misses=feat["misses"],
                              startup_ns=startup, native_ns=median(native[case].values())))
    return cells


def features_from_profiles(profiles, fill):
    counts = {tuple(p.get(site, 0) for site in (fill["queue_site"], fill["fill_site"], ELIGIBLE)) for p in profiles}
    if len(counts) != 1:
        raise ValueError("repeated queue, fill or eligible-read counts differ")
    return counts.pop()


def fit(cells, names):
    rows, targets = [], []
    for cell in cells:
        time = Fraction(cell["native_ns"])
        rows.append([Fraction(cell[k]) / time for k in names])
        targets.append(1 - Fraction(cell["startup_ns"]) / time)
    return dict(zip(names, nonnegative_prices(rows, targets), strict=True))


def calibration():
    fill = fill_clock.calibration()
    cells = historical_cells(fill)
    inputs = sorted(c["input_sha256"] for c in cells)
    assert len(set(inputs)) == sum(s[0] for s in HISTORY.values())
    return dict(queue_site=fill["queue_site"], fill_site=fill["fill_site"], read_site=16024, eligible_site=int(ELIGIBLE),
                line_bytes=64, sets=512, knots=fill["knots"], history_inputs=inputs,
                ns_per_queue_visit=fill["ns_per_queue_visit"], prices={k:fit(cells, names) for k,names in FEATURES.items()})


def forecast(model, queue, fill, reads, misses):
    counts = (queue, fill, reads, misses)
    if not all(type(v) is int and v >= 0 for v in counts) or not misses <= reads <= queue:
        raise ValueError("invalid queue, fill or visited-load counts")
    startup = fill_clock.interpolate(model["knots"], "fill_visits", fill)
    if startup is None:
        return dict.fromkeys(MODELS)
    features = dict(queue=queue, rejections=queue-reads, misses=misses)
    prices = {BASELINE: startup + model["ns_per_queue_visit"] * queue}
    for name, terms in model["prices"].items():
        prices[name] = startup + sum(price*features[k] for k,price in terms.items())
    return prices


def summarize(cells):
    result = {}
    for name in MODELS:
        errors = [abs(c["signed_relative_error"][name]) for c in cells if c["forecast_ns"][name] is not None]
        result[name] = dict(cases=len(cells), priced=len(errors), within_20_percent=sum(e <= .2 for e in errors),
                            median_absolute_relative_error=median(errors) if errors else None,
                            maximum_absolute_relative_error=max(errors) if errors else None)
    return result


def order_pairs(cells):
    by_pair = {(c["family"], c["scale"]): c for c in cells}
    pairs = []
    for width in ("narrow", "wide"):
        for scale in sorted({c["scale"] for c in cells}):
            fwd, rev = (by_pair[(width + "-" + order, scale)] for order in ("forward", "reverse"))
            assert all(fwd[k] == rev[k] for k in ("queue_visits", "fill_visits", "reads"))
            diff = {k: None if None in (fwd["forecast_ns"][k], rev["forecast_ns"][k]) else
                    rev["forecast_ns"][k] - fwd["forecast_ns"][k] for k in MODELS}
            pairs.append(dict(width=width, scale=scale, reverse_minus_forward_misses=rev["misses"]-fwd["misses"],
                              native_delta_ns=rev["median_native_ns"]-fwd["median_native_ns"], forecast_delta_ns=diff,
                              native_ranges_disjoint=max(fwd["native_ns"]) < min(rev["native_ns"]) or
                                                     max(rev["native_ns"]) < min(fwd["native_ns"])))
    return pairs


def score(rows, cases):
    model = calibration()
    blind = checked(HERE / "predictions.json", PREDICTIONS_SHA)
    assert blind.keys() == {c["case"] for c in cases}
    digests = {c["input_sha256"] for c in cases}
    assert len(digests) == len(cases) == 18 and not digests.intersection(model["history_inputs"])
    grouped = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        reps = grouped[row["graph"]][row["mode"]]
        assert row["rep"] not in reps and row["cpu_ns"] > 0 and row["solver"] == "frontier"
        reps[row["rep"]] = row
    cells = []
    for case in cases:
        by_mode = grouped.pop(case["case"])
        assert set(by_mode) == {"native", "histogram", "locality"}
        for mode, n in (("native",9), ("histogram",2), ("locality",2)):
            assert by_mode[mode].keys() == set(range(n))
            assert all(r["stdout_sha256"] == case["stdout_sha256"] for r in by_mode[mode].values())
        q, f, reads = features_from_profiles((r["sites"] for r in by_mode["histogram"].values()), model)
        local = {(r["locality"]["reads"], r["locality"]["misses"]) for r in by_mode["locality"].values()}
        assert len(local) == 1
        measured, misses = local.pop()
        assert measured == reads
        times = {m:[v[i]["cpu_ns"] for i in sorted(v)] for m,v in by_mode.items()}
        actual = median(times["native"])
        forecasts = forecast(model, q, f, reads, misses)
        expected = dict(input_sha256=case["input_sha256"], queue_visits=q, fill_visits=f, reads=reads, misses=misses,
                        forecast_ns=forecasts)
        if expected != blind[case["case"]]:
            raise ValueError("measured features or forecast differed from the frozen input")
        cells.append(dict(case=case["case"], family=case["family"], scale=case["scale"], input_sha256=case["input_sha256"],
                          queue_visits=q, fill_visits=f, reads=reads, misses=misses, native_ns=times["native"],
                          median_native_ns=actual, histogram_cpu_ns=times["histogram"], locality_cpu_ns=times["locality"],
                          forecast_ns=forecasts, signed_relative_error={k:None if v is None else v/actual-1
                                                                        for k,v in forecasts.items()}))
    assert not grouped
    return dict(model=model, cells=cells, overall=summarize(cells), order_pairs=order_pairs(cells),
                by_family={f:summarize([c for c in cells if c["family"] == f]) for f in sorted({c["family"] for c in cells})})
