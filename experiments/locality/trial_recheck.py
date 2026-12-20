"""Check the v15r1 timings on two other CPUs with fresh native and metered runs."""
import argparse
from fractions import Fraction
import json

from . import (crossover_replay as crossover, default_model as model, long_worker, revision,
               trial_limits as limits, trial_pages, trial_v15r1, worker_replay)
from collect import require, uint

CPUS = (1, 3)
PIN = "05645ad0edbe8f8c773c11397b92465adc6f9c1c4df3b1432c4ad750ac665751"
PROSPECTIVE_PIN = "8ff9769592d1c068c0ea988b06ec0c80699184c092718ff72a32185e1fcd4d57"
# Four inputs covered the five largest held-out errors. Also measure
# the narrow keys with exactly the same four prefix executables.
INPUTS = ((limits.CHALLENGES, "prefixes", ("262144/narrow", "262144/wide")),
          (limits.RECORDS, "records", ("32768/ordered",)),
          (limits.LINEAGE, "ancestors", ("256/shuffled",)),
          (limits.QUERIES, "ledger", ("2048/shuffled",)))


def selected():
    result = []
    for batch, problem, samples in INPUTS:
        specs = limits.registered(batch)
        for sample in samples:
            matches = [s for s in specs if s["problem"] == problem and s["label"].split("/", 1)[1] == sample]
            require(len(matches) == 4 and len({s["input_sha256"] for s in matches}) == 1, "different recheck input")
            result.extend(matches)
    return result


def read(*, prospective=False):
    name = "v15r1-prospective-recheck.json.gz" if prospective else "v15r1-recheck.json.gz"
    data = revision.read(model.HERE / name)
    require(model.fingerprint(data) == (PROSPECTIVE_PIN if prospective else PIN), "different v15r1 recheck archive")
    return data


def readings(data, specs):
    """Keep the four native times and both independent meter predictions per CPU."""
    native = data["native"]
    require(set(native) == {s["packet"] for s in specs} and len(set(native.values())) == len(specs),
            "different native packets")
    frozen = model.read_model()
    seen = set()
    result = []
    for cpu, run in zip(CPUS, data["runs"], strict=True):
        expected = dict(limits.read(0, limits.UNSEEN)["meta"], cpu=cpu, sha256=dict(server=trial_v15r1.SERVER))
        require(model.exact_object(run["meta"], expected), "different recheck server or CPU")
        times = [dict(native=[], projected=[]) for _ in specs]
        plan = ((i + side, meter) for i in range(0, len(specs), 2)
                for side, meter in long_worker.language_order(cpu == CPUS[1]))
        for (i, meter), row in zip(plan, run["rows"], strict=True):
            require(set(row) == {"index", "metered", "elapsed_ns", "receipt"}
                    and uint(row["index"], "index") == i and row["metered"] is meter, "different recheck order")
            spec = specs[i]
            receipt, ns, _ = crossover.checked_trial(spec, row, "metered" if meter else "native",
                                                      long_worker.LIMIT, seen)
            packet = spec["packet"]
            require(receipt["request_sha256"] == (packet if meter else native[packet]), "different recheck packet")
            if meter:
                worker_replay.checked_work(spec, receipt, frozen, client=model.R1_CLIENT)
                estimate = model.predict(receipt["result"], frozen)["worker_projection"]
                times[i]["projected"].append(estimate["estimated_cpu_ns"])
            else:
                times[i]["native"].append(ns)
        require(all(len(t["native"]) == 4 and len(t["projected"]) == 2 for t in times), "missing recheck readings")
        result.append(times)
    return result


def score(*, prospective=False):
    # The original recheck selected five inputs after seeing the errors.
    # For the new problems we repeat the entire registered schedule.
    specs = trial_v15r1.packets("prospective") if prospective else selected()
    runs = readings(read(prospective=prospective), specs)
    cases = []
    for i, spec in enumerate(specs):
        target = [sum(sorted(run[i]["native"])[1:3]) for run in runs]
        predicted = [run[i]["projected"][0] for run in runs]
        ratios = [Fraction(2 * ns, t) for ns, t in zip(predicted, target, strict=True)]
        factor = max(max(r, 1 / r) for r in ratios)
        cases.append(dict(case=spec["case"], median_native_ns=[t / 2 for t in target], projected_ns=predicted,
                          factor=float(factor), within130=factor <= Fraction(13, 10)))
    clear = correct = 0
    for a, b in zip(cases[::2], cases[1::2], strict=True):
        winner = trial_pages.direction(a["median_native_ns"], b["median_native_ns"], clear=True)
        if winner:
            clear += 1
            correct += winner == trial_pages.direction(a["projected_ns"], b["projected_ns"])
    return dict(authority="diagnostic_only", selected_after_measurement=not prospective, cpus=CPUS, cases=cases,
                within130=sum(row["within130"] for row in cases), clear=clear, correct=correct)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prospective", action="store_true", help="replay all 72 cases of the new problems")
    print(json.dumps(score(prospective=parser.parse_args().prospective), indent=2, allow_nan=False))
