"""Validate and compare the two registered ordinary device captures."""
import argparse
import json
from pathlib import Path

from . import crossover_replay as crossover, default_model as model, device, revision, solver_pairs
from collect import require

FORWARD = model.HERE / "device-replay.json.gz"
REVERSE = model.HERE / "device-reverse.json.gz"
LONG_FORWARD = model.HERE / "device-long-replay.json.gz"
LONG_REVERSE = model.HERE / "device-long-reverse.json.gz"
CLANG_FORWARD = model.HERE / "device-clang-replay.json.gz"
CLANG_REVERSE = model.HERE / "device-clang-reverse.json.gz"
WINDOW_FORWARD = model.HERE / "device-window-replay.json.gz"
WINDOW_REVERSE = model.HERE / "device-window-reverse.json.gz"
MEMORY_FORWARD = model.HERE / "device-memory-replay.json.gz"
MEMORY_REVERSE = model.HERE / "device-memory-reverse.json.gz"
PINS = {
    MEMORY_FORWARD: "f219cfbc11052f034ad44b2a8043a5f965f5f1b206f9299c13562eab6dfaeac3",
    MEMORY_REVERSE: "d6951b2c59ec96de41ac00729cf31df0d3bc5e67c9f65af24d69523a2ba207f2",
    WINDOW_FORWARD: "fc7209873e6115d16c3dab84fb3d3ada150f5c4479a63a4f2dabbf9a02990792",
    WINDOW_REVERSE: "ad495942e397b532ecc83875573cc6b330d26b0d6d20d901837f8155e0c3f4a9",
    FORWARD: "2b90dec2c3e5f16ad004650269864c05ca493d43dc5d91f787597964107c100f",
    REVERSE: "fa0cfed59cdf9b19b11988aa5c2c7f1cdbcbf0e3d676836fd8a9d6eed96d3e9e",
    LONG_FORWARD: "e9a584e1224004f200db6d64f837f17a46494db2ee4da26293cf8db90d65a041",
    LONG_REVERSE: "f5c98c5e56db37c65b44778e096b45551c82482f5adc2695446f88d452bf000a",
    CLANG_FORWARD: "7fe146cc02706d43ee135847c6e85a5e03707e48bb1b61362145c44092a4286b",
    CLANG_REVERSE: "ee9161b1e2eb2e6e0b04d2cbcb5ae3070066de0d816c944b6685314df6280da1",
}


def checked(data, packets=None, *, panel=device.STANDARD, reverse=None):
    """Bind the entire schedule, including the crossover request for every limit."""
    if reverse is None:
        first = data["rows"][0]["trials"][0]["receipt"]["request_sha256"]
        reverse = first == device.registered(panel)[-1]["ordinary"]
    specs = device.registered(panel, reverse=reverse)
    ordinary = device.requests(specs, "ordinary")
    if packets:
        crossover.verify_packets(data, packets, offset=0, count=panel.count, expected=ordinary)
    rows, run = crossover.checked_rows(data, specs, offset=0, count=panel.count, ordinary=ordinary,
                                       native=device.requests(specs, "native"))
    run["order"] = "reverse" if reverse else "forward"
    run["registration"] = panel.registration
    # Independently decode the public reports. Preserve the first run's
    # individual charges so a rank reversal can be traced to the price table.
    frozen = model.read_model()
    prices = frozen["prices"] | frozen["rep_prices"]
    for s, row, group in zip(specs, rows, data["rows"], strict=True):
        reports = [t["receipt"]["result"]["work_measurement"] for t in group["trials"] if t["arm"] == "metered"]
        for i, (report, expected) in enumerate(zip(reports, row["estimates"], strict=True)):
            work = model.report_features(report, frozen["engine"])
            charges = {k: model.priced_units(work, k) * price for k, price in prices.items()}
            require((sum(charges.values()) + model.TICKS - 1) // model.TICKS == expected,
                    "public report differs from worker estimate")
            if i == 0:
                row["charges"] = charges
        report = reports[0]
        row["work"] = report["instructions"] + report["rep_bytes"]
        row["spec"] = s
    return rows[::-1] if reverse else rows, run


def read(path, packets=None):
    data = revision.read(path)
    sha = model.fingerprint(data)
    installed = path.parent.resolve() / path.name
    name = installed if installed in PINS else path.resolve()
    if name in PINS:
        require(sha == PINS[name], "different registered device capture")
    else:
        require(packets or sha in PINS.values(), "supply --requests for a new capture")
    return data


def repeated(schedules):
    stats = solver_pairs.repeatability(schedules)
    examples = []
    for group in zip(*schedules.values(), strict=True):
        estimates = [ns for row in group for ns in row["estimates"]]
        low, high = min(estimates), max(estimates)
        for order, row in zip(schedules, group, strict=True):
            for cell in row["cells"]:
                ms = cell["limit_ms"]
                if len(cell["native"]) == 1 and low <= ms * 1_000_000 < high:
                    examples.append(dict(case=row["case"], limit_ms=ms, target=order,
                                         native=next(iter(cell["native"])), estimates_ns=estimates))
    require(len(examples) == stats["flips"], "inconsistent repeat decisions")
    return dict(stats, changed_decisions=examples)


def results(panel):
    from . import device_metrics

    schedules, runs, responses = {}, {}, set()
    forward, reverse = (model.HERE / f"{panel.name}-{order}.json.gz" for order in ("replay", "reverse"))
    for name, path, cpu in (("forward", forward, 1), ("reverse", reverse, 3)):
        data = read(path)
        require(data["meta"]["cpu"] == cpu, "different pinned CPU")
        schedules[name], runs[name] = checked(data, panel=panel, reverse=path == reverse)
        for group in data["rows"]:
            for trial in group["trials"]:
                sha = trial["receipt"]["sse_sha256"]
                require(sha not in responses, "repeated worker response")
                responses.add(sha)
    score = dict(runs=runs, launches=len(responses), repeatability=repeated(schedules),
                 comparisons=device_metrics.compare(schedules["forward"], schedules["reverse"], panel))
    return schedules, score


def registered_score(panel=device.STANDARD):
    return results(panel)[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--requests", type=Path)
    device.select_panel(parser)
    args = parser.parse_args()
    panel = args.panel
    if args.pack:
        if not args.requests or not args.archive or args.archive.exists():
            parser.error("supply the original --requests and a new --archive")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
        result = checked(data, args.requests, panel=panel)[1]
        revision.write(args.archive, data)
    elif args.archive:
        result = checked(read(args.archive, args.requests), args.requests, panel=panel)[1]
    elif args.requests:
        parser.error("--requests requires --archive")
    else:
        result = registered_score(panel)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
