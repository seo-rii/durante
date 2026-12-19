"""Balanced native controls for the paired solvers and compiler builds."""
import argparse
from collections import defaultdict
from itertools import product
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import benchmark, default_model as model, device, revision
from collect import pid, require, uint


ROUNDS = 16
CPUS = (0, 2)
WILLIAMS = (0, 1, 15, 2, 14, 3, 13, 4, 12, 5, 11, 6, 10, 7, 9, 8)
TIMEOUT = 20
# The direct path, including child limits and wait4, is shared by these
# reviewed revisions. The C timer gained stdin and a lighter outer launch.
DIRECT_TIMER = "a222f4294be9953bae40325a3fbae61651c08077645377e95bf874c708ee2339"
WITH_TIMER_INPUT = "be5c8a6686342dedec06bdf0cc93728539943ecbc63735f89d80aaddea8c3215"
# This revision splits the error message after wait4 according to
# which limit failed. All successful receipts use the same path.
PRIOR_WRAPPER = "d896ad21209f8028e5adf2801d12f2d61b5bfaddad2327e538f3a425f1358fb8"
FIXED_CAPTURE = "27c5b35ad943833f1335afa425a56869f878c9ea15578ee96df0836fc72bc8d0"
# Other studies can now supply a stdout limit. This collector leaves
# both pipes at the same default size as in the fixed-limit wrapper.
TIMER_WRAPPER = "f075e503e65636496658a02d8686ab920c8d3f00dd1002f02c758438d1ab489d"


STANDARD = (device.STANDARD,)
BUILDS = (device.LONG, device.CLANG)
WINDOW = (device.WINDOW,)
MEMORY = (device.MEMORY,)


def specifications(*, panels=STANDARD):
    return [s for panel in panels for s in device.registered(panel)]


def schedule(specs, cpu, *, panels=STANDARD):
    """Balance positions and ordered adjacent pairs at both levels, within each design."""
    require(uint(cpu, "CPU") in CPUS, "unexpected CPU")
    require(panels in (STANDARD, BUILDS, WINDOW, MEMORY), "unexpected native panel")
    groups = defaultdict(dict)
    if panels == BUILDS:
        # A block has two nearby sizes, both distributions and both algorithms.
        # Run the other compiler immediately on the identical input.
        n = device.LONG.count
        require(len(specs) == 2 * n, "incomplete compiler design")
        for index, (a, b) in enumerate(zip(specs[:n], specs[n:], strict=True)):
            require(a.keys() == b.keys() and {k for k in a if a[k] != b[k]} ==
                    {"binary_sha256", "native", "ordinary"}, "unmatched compiler builds")
            groups[a["problem"], a["level"] // 2][a["level"] % 2, a["variant"], a["method"]] = index
        cells = list(product(range(2), repeat=3))
        expected = set(product(device.LONG.problems, range(2)))
        design = (0, 1, 7, 2, 6, 3, 5, 4)
    else:
        for index, s in enumerate(specs):
            groups[s["problem"], s["seed"]][s["level"], s["variant"], s["method"]] = index
        cells = list(product(range(4), range(2), range(2)))
        expected = set(product(panels[0].problems, panels[0].seeds))
        design = WILLIAMS
        require(len(specs) == panels[0].count, "wrong number of inputs")
    require(set(groups) == expected and all(sorted(group) == cells for group in groups.values()),
            "incomplete block design")
    blocks = sorted(groups, key=model.fingerprint)
    # Vary the order of Williams rows independently per block so that a
    # round does not always start every task on the same algorithm/size.
    width = len(design)
    offsets = {k: sorted(range(ROUNDS), key=lambda r: model.fingerprint((k, r))) for k in blocks}
    order = []
    for r in range(ROUNDS):
        # The window follow-up has only two seed blocks, alternating AB / BA.
        for i in design[:len(blocks)]:
            key = blocks[(i + r) % len(blocks)]
            offset = offsets[key][r]
            for j in design:
                cell = cells[(j + offset) % width]
                index = groups[key][cell]
                if panels == BUILDS:
                    # Offsets 0..7 and 8..15 visit each position once in
                    # opposite orders. Alternate which build goes first.
                    first = (j + offset // width) % 2
                    order.extend((index + first * n, index + (1 - first) * n))
                else:
                    order.append(index)
    return order[::-1] if cpu == 2 else order


def metadata(cpu, order, name, kernel, aslr, *, panels=STANDARD):
    require(all(isinstance(s, str) and s for s in (name, kernel)) and uint(aslr, "ASLR") in (1, 2),
            "missing host or disabled ASLR")
    overhead = benchmark.overhead
    panel = panels[0]
    registration = panel.registration
    build = {f"{lang}-{i}": cmd for (lang, i), cmd in device.commands(panel)}
    if panels == BUILDS:
        registration = [panel.registration, device.CLANG.registration]
        build.update({f"clang-{lang}-{i}": cmd for (lang, i), cmd in device.commands(device.CLANG)})
    return dict(schema=1, registration=registration, sources=device.sources(panel),
                cpu=cpu, model=name, kernel=kernel, affinity=[cpu], aslr_disabled=False, randomize_va_space=aslr,
                boundary="direct_exec_wait4_user_plus_system", stdin="regular_file", timeout_s=TIMEOUT,
                child_env=overhead.CHILD_ENV.copy(), timer_sha256=benchmark.sha(Path(overhead.__file__).read_bytes()),
                build=build,
                rounds=ROUNDS, reverse=cpu == 2, schedule_sha256=model.fingerprint(order))


def host(cpu, order, *, panels=STANDARD):
    info = benchmark.overhead.host_identity(cpu)
    require(info["affinity"] == [cpu] and not int(Path("/proc/self/personality").read_text(), 16) & 0x40000,
            "expected one pinned CPU and ordinary ASLR")
    return metadata(cpu, order, info["cpu"]["model name"], info["kernel"],
                    int(Path("/proc/sys/kernel/randomize_va_space").read_text()), panels=panels)


def files(root, specs, panel=device.STANDARD):
    """Prepare each input once outside the timed sequence, checking both registered methods."""
    paths = device.build(root, panel)
    hashes = {k: benchmark.sha(path.read_bytes()) for k, path in paths.items()}
    inputs, cases = {}, []
    for s in specs:
        lang = s["language"]
        key = lang, s["method"]
        require(hashes[key] == s["binary_sha256"], "different solver binary")
        digest = s["input_sha256"]
        if digest not in inputs:
            text = panel.languages[lang].make(s["problem"], s["n"], s["variant"], s["seed"])
            require(benchmark.sha(text) == digest, "different generated input")
            inputs[digest] = root / digest
            inputs[digest].write_bytes(text)
        require(inputs[digest].stat().st_size == s["input_bytes"], "different input size")
        cases.append((paths[key], inputs[digest]))
    return cases


def identity(position, index, s, *, panels=STANDARD):
    count = sum(panel.count for panel in panels)
    return dict(round=position // count + 1, index=index, case=s["case"],
                binary_sha256=s["binary_sha256"], input_sha256=s["input_sha256"], stdout_sha256=s["expected_sha256"],
                exit_code=0, reaped=True, timed_out=False, output_limit=False, error=None, stderr="")


def measure(position, index, spec, binary, stdin, *, panels=STANDARD):
    with stdin.open("rb") as stream:
        stream.seek(0)
        run = benchmark.overhead.run_timed([binary], timeout=TIMEOUT, stdin=stream, page_faults=True)
    require(not benchmark.overhead.process_error(run) and run["stdout"] == f"{spec['output']}\n".encode()
            and benchmark.sha(run["stdout"]) == spec["expected_sha256"], "failed native run " + spec["case"])
    # Retain the actual wait status, resource usage and output digest for replay.
    usage = run.pop("metrics")
    run["stderr"] = run["stderr"].decode("ascii")
    run["stdout_sha256"] = benchmark.sha(run.pop("stdout"))
    times = {k + "_ns": round(usage[k + "_seconds"] * 1e9) for k in ("wall", "user", "system", "cpu")}
    return dict(identity(position, index, spec, panels=panels) | run, peak_rss_kib=usage["peak_rss_kib"],
                minor_faults=usage["minor_faults"], major_faults=usage["major_faults"], **times)


def capture(cpu, *, panels=STANDARD):
    specs = specifications(panels=panels)
    order = schedule(specs, cpu, panels=panels)
    affinity = os.sched_getaffinity(0)
    require(cpu in affinity, "unavailable CPU")
    try:
        os.sched_setaffinity(0, {cpu})
        meta = host(cpu, order, panels=panels)
        with TemporaryDirectory() as tmp:
            cases = []
            for panel in panels:
                root = Path(tmp) / panel.name
                root.mkdir()
                cases.extend(files(root, specs[len(cases):len(cases) + panel.count], panel))
            rows = [measure(i, j, specs[j], *cases[j], panels=panels) for i, j in enumerate(order)]
            for key, column in (("binary_sha256", 0), ("input_sha256", 1)):
                checked = {p[column]: s[key] for p, s in zip(cases, specs, strict=True)}
                require(all(benchmark.sha(p.read_bytes()) == sha for p, sha in checked.items()),
                        "changed file during capture")
        require(host(cpu, order, panels=panels) == meta, "changed host or sources during capture")
        return dict(meta=meta, rows=rows)
    finally:
        os.sched_setaffinity(0, affinity)


def validate(data, *, panels=STANDARD):
    require(isinstance(data, dict) and set(data) == {"meta", "rows"} and isinstance(data["meta"], dict)
            and {"cpu", "model", "kernel", "randomize_va_space"} <= data["meta"].keys()
            and isinstance(data["rows"], list), "unexpected native archive")
    meta = data["meta"]
    specs = specifications(panels=panels)
    order = schedule(specs, meta["cpu"], panels=panels)
    expected = metadata(meta["cpu"], order, meta["model"], meta["kernel"], meta["randomize_va_space"],
                        panels=panels)
    if (expected["timer_sha256"] == TIMER_WRAPPER
            and meta.get("timer_sha256") in (DIRECT_TIMER, WITH_TIMER_INPUT, PRIOR_WRAPPER, FIXED_CAPTURE)):
        expected["timer_sha256"] = meta["timer_sha256"]
    require(model.fingerprint(meta) == model.fingerprint(expected), "different native contract")
    results = [dict(spec=s, case=s["case"], references=[]) for s in specs]
    for i, (index, row) in enumerate(zip(order, data["rows"], strict=True)):
        require(isinstance(row, dict), "missing native receipt")
        numbers = {k: uint(row.get(k), k) for k in ("pid", "peak_rss_kib", "minor_faults", "major_faults",
                                                    "wall_ns", "cpu_ns", "user_ns", "system_ns")}
        require(model.exact_object(row, identity(i, index, specs[index], panels=panels) | numbers),
                "wrong native run or order")
        require(pid(row["pid"]) and row["wall_ns"] and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0
                and not (row["user_ns"] % 1000 or row["system_ns"] % 1000), "invalid wait4 timing")
        results[index]["references"].append(row["cpu_ns"])
    require(all(len(r["references"]) == ROUNDS for r in results), "incomplete native coverage")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--compilers", dest="panels", action="store_const", const=BUILDS)
    choice.add_argument("--window", dest="panels", action="store_const", const=WINDOW)
    choice.add_argument("--memory", dest="panels", action="store_const", const=MEMORY)
    parser.set_defaults(panels=STANDARD)
    parser.add_argument("--cpu", type=int, choices=CPUS)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    if args.capture and (args.cpu is None or args.archive.exists()):
        parser.error("capture needs --cpu and a new --archive path")
    data = capture(args.cpu, panels=args.panels) if args.capture else revision.read(args.archive)
    results = validate(data, panels=args.panels)
    if args.cpu is not None:
        require(data["meta"]["cpu"] == args.cpu, "different CPU")
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(dict(cpu=data["meta"]["cpu"], cases=len(results), launches=len(data["rows"]),
                          sha256=model.fingerprint(data))))


if __name__ == "__main__":
    main()
