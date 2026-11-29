"""Replay all native collection rounds and compare the four sets of resolved IFUNC slots."""
import argparse
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import tarfile

from collect import HERE, MASK, SAMPLES, STUDIES, digest, read, schedule

ARCHIVE = "70d90fb8b2e66f13eb7ee9b1d3b7c9fee7d48ddd7f3b5bfb7cacffa57addcecc"
PLAN = "66c17da3c991bfca46e76b05c7713fcc39368a9ffad2dd3bee2a7467a550fa3d"
ARMS = ("native", "masked", "meter-host", "meter-v2")


def require(test, message):
    if not test:
        raise ValueError(message)


def selectors(study, observed):
    original = HERE.parent / study
    registered = read(original / "registration.json")
    plan = read(original / "frozen.json")
    case = SAMPLES[study][0]
    expected = plan["cases"][case]
    require(digest((original / "frozen.json").read_bytes()) == registered["payload"]["plan.json"] and
            observed["case"] == case and observed["mask"] == MASK and
            observed["elf_sha256"] == expected["elf_sha256"] == registered["payload"]["bin/" + case] and
            observed["input_sha256"] == expected["stdin_sha256"] == registered["payload"][expected["stdin"]] and
            observed["expected_sha256"] == expected["expected_sha256"], "different original workload")
    arms = observed["runs"]
    require(set(arms) == set(ARMS) and set(arms["native"]) and
            all(set(a) == set(arms["native"]) for a in arms.values()), "different relocation slots")
    for addr in arms["native"]:
        require(int(addr, 16) > 0 and all(a[addr]["resolver"] == arms["native"][addr]["resolver"] and
                a[addr]["resolver"] and a[addr]["target"] and int(a[addr]["pc"], 16) > 0
                for a in arms.values()), "unidentified selector or target")

    def changed(left, right):
        return sum(arms[left][a] != arms[right][a] for a in arms[left])

    selected = {}
    for symbol in ("memcpy", "memmove", "memset", "memcmp"):
        addrs = [addr for addr, v in arms["native"].items() if symbol in v["resolver"]]
        require(len(addrs) == 1, "missing or ambiguous resolver for " + symbol)
        selected[symbol] = {arm: arms[arm][addrs[0]]["target"] for arm in ARMS}
    return dict(slots=len(arms["native"]), native_host_vs_native_mask=changed("native", "masked"),
                native_host_vs_meter_host=changed("native", "meter-host"),
                native_mask_vs_meter_v2=changed("masked", "meter-v2"), memory_functions=selected)


def measurements(plan, trials):
    times = defaultdict(list)
    for (rep, case, order, arm), row in zip(schedule(plan), trials, strict=True):
        require(tuple(row[k] for k in ("study", "group", "solver")) == case and
                rep == row["round"] and row["order"] == order and arm == row["arm"], "different paired schedule")
        require(all(type(row[k]) is int and row[k] >= 0 for k in
                ("cpu_us", "utime_us", "stime_us", "minflt", "majflt", "maxrss_kb", "nvcsw", "nivcsw")) and
                row["cpu_us"] == row["utime_us"] + row["stime_us"] > 0, "different CPU accounting")
        times[case, arm].append(row["cpu_us"])
    cases = {}
    for study, groups in plan["groups"].items():
        for group, solvers in groups.items():
            for solver in solvers:
                case = (study, group, solver)
                reference = (study, group, solvers[0])
                cpu, ratios = {}, {}
                for arm in ("host", "matched"):
                    require(len(times[case, arm]) == 2 * plan["rounds"], "missing repetitions")
                    # Each arm's sample count is even, so its integer median can end in half a microsecond.
                    cpu[arm] = Fraction(median(times[case, arm]))
                    ratios[arm] = cpu[arm] / Fraction(median(times[reference, arm]))
                shift = ratios["matched"] / ratios["host"] - 1
                cases["/".join(case)] = dict(median_cpu_us={k: str(v) for k, v in cpu.items()},
                                             reference_ratios={k: str(v) for k, v in ratios.items()},
                                             relative_ratio_shift=str(shift))
    return cases


def replay(directory=None):
    p = HERE / "protocol.json"
    require(digest(p.read_bytes()) == PLAN, "different original protocol")
    plan = read(p)
    files = {study + ".json" for study in STUDIES} | {"host.json", "trials.jsonl"}
    if directory:
        data = {name: (directory / name).read_bytes() for name in files}
    else:
        archive = HERE / "evidence.tar.gz"
        require(digest(archive.read_bytes()) == ARCHIVE, "different published archive")
        with tarfile.open(archive) as tar:
            require(sorted(tar.getnames()) == sorted(files), "different evidence members")
            data = {name: tar.extractfile(name).read() for name in files}
    resolutions = {s: selectors(s, json.loads(data[s + ".json"])) for s in STUDIES}
    rows = [json.loads(line) for line in data["trials.jsonl"].splitlines()]
    host = json.loads(data["host.json"])
    require(type(host["cpu"]) is int and host["cpu"] >= 0 and host["kernel"] and host["cpu_model"], "missing local host")
    if not directory:
        require(host["cpu"] == plan["cpu"], "different registered timing CPU")
    ticks = []
    for phase in ("before", "after"):
        record, = (line.split() for line in host[phase] if line.split()[0] == f"cpu{host['cpu']}")
        ticks.append(int(record[8]))
    require(ticks[1] >= ticks[0], "invalid CPU steal times")
    cases = measurements(plan, rows)
    for study, method in (("string_matching", "point"), ("path_mwis", "baseline")):
        previous = read(HERE.parent / study / "results.json")["boots"]
        expected = {group + "-" + solver for group, solvers in plan["groups"][study].items()
                    for solver in solvers[1:]}
        require(all(set(previous[phase][method]["cases"]) == expected for phase in ("primary", "repeat")),
                "different historical panel")
        for case in sorted(expected):
            values = {Fraction(v) for phase in ("primary", "repeat")
                      for v in previous[phase][method]["cases"][case]["model"]}
            require(len(values) == 1, "original score varied across boots or samples")
            score, = values
            result = cases[study + "/" + case.replace("-", "/")]
            result["research_model_ratio"] = str(score)
            result["research_absolute_relative_error"] = {
                arm: str(abs(score / Fraction(ratio) - 1)) for arm, ratio in result["reference_ratios"].items()}
    return dict(host_cpu=host["cpu"], model=host["cpu_model"], steal_ticks=ticks[1] - ticks[0],
                native_trials=len(rows), major_faults=sum(r["majflt"] for r in rows),
                selectors=resolutions, cases=cases)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--observations", type=Path, help="instead replay a fresh directory from collect.py")
    cli.add_argument("--verify", type=Path, help="compare all fields with this published result")
    args = cli.parse_args()
    result = replay(args.observations)
    if args.verify:
        require(result == read(args.verify), "different published results")
        print("Verified static dispatch observations, all 768 scheduled native runs and solver/reference ratios.")
    else:
        print(json.dumps(result, indent=2))
