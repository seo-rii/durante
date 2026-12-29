"""Check two native recordings and normal measurements from one target-ready schedule."""
import argparse
from collections import Counter
import json

from . import (default_model as model, trial_badge_aisle, trial_candidate, trial_compute_repeat as repeat,
               trial_counters, trial_depot_zone,
               trial_ids_steps, trial_join_pairs, trial_judge_grid as grid, trial_links_grid as study, trial_owner_span,
               trial_price_flow, trial_ready as worker, trial_routing_sum, trial_stamp_queue,
               trial_window_results as windows, worker_clock)
from collect import require


REPEATS = {
    trial_stamp_queue: {
        0: "c5286f1dde57625de22235e4be4a4a635936da4110bb62b1bafaacdc5f1c2e0a",
        2: "7447b95ae48ab7bdf51aa14d8329fcd2f3f5861dfc7ac1df23f873d72258ee74",
    },
    trial_badge_aisle: {
        0: "24c66a7a5775a56f656df5c525c80ad3199e4899121d872ade601793ef57f32a",
        2: "609a3d044a29cb28a61cc8f4260214d116ada0c388d573277f46e606f6e14959",
    },
    trial_depot_zone: {
        0: "b65f253e6d61f7fb413efb9bd7bff221df8c3b442b059ae5a39b9577ecce0963",
        2: "3b80b129e61282aca1c93583a676cb7c489fdfa9ca3fff352edeb403ac85300b",
    },
    trial_price_flow: {
        0: "d72bcbb32f3394214ee229cf654955614fb3e88fb2c9a622effdfd47a74ebf70",
        2: "9fb51362c77dd3c10fa1c345f9938ff8881064aee657206471bf3b3da6aa87ba",
    },
    trial_join_pairs: {
        0: "d72e5351c6c6f6c6d5ceb055bcb782ba0681a9eeaf41231a4140dc6d0274d8da",
        2: "09c8d4486528642c571ae2aa21552888826fbf8461a114bba29e3a83ab182ec8",
    },
    trial_ids_steps: {
        0: "98aa740b0a86aeb4fb8c565f2403d83c7f182311046578e03a2cdd0a78887d74",
        2: "151334f8fc16e17d1cc9df00710917272b418c28c3e21687bf80fbf7a282d6d9",
    },
    trial_owner_span: {
        0: "c0a9bcd914413ffbb2505b119937888a6fe8ff14e540578c66cb0c5d577cab5d",
        2: "c7dae6cece6680d617677b8214774b24b9c1833ee9cb125a86f90619ba370bb5",
    },
    study: {
        0: "0ee7375c2bcf3f4540a4e11c4f50152951f586b6d0a2f11d7a01839a73f1e636",
        2: "7b3cf0d6e0681dec47e2c1f78c91547a8df70f1fae01f70367040c762057822f",
    },
    trial_routing_sum: {
        0: "242aa42685fc414f26fb22a846fb5c0e8e2b8e0dea559c6077a6b96b895aa1b5",
        2: "515765229a7c48f3dec3265bd122e147b7d5edc750b89ca62bb78936bbd031e1",
    },
}


def read_repeat(cpu, *, registration=study):
    require(registration in REPEATS and type(cpu) is int and cpu in REPEATS[registration],
            "unregistered repeat schedule or CPU")
    name = registration.GROUPS[1]
    return trial_counters.pinned(f"{name}-repeat-cpu{cpu}.json.gz", REPEATS[registration][cpu])


def acquire(frozen, *, registration=study, seen=None):
    """Verify all six archives, sharing the duplicate check across both rounds and all CPUs."""
    require(registration in REPEATS, "unregistered repeat schedule")
    if seen is None:
        seen = set()
    start = len(seen)
    groups, sources, reports = worker.recording(frozen, seen, ready=True, pair=registration.GROUPS)
    native = []
    sources["repeat"] = Counter()
    for cpu in trial_candidate.WORKER_CPUS:
        data = read_repeat(cpu, registration=registration)
        worker.checked(data, registration.GROUPS[0], cpu, seen)
        native.append(data)
        sources["repeat"].update(worker.native_sources(data))
    second = repeat.references(registration.BATCH, native)
    launches = sum(sum(sources[k].values()) for k in ("native", "repeat"))
    count = len(seen) - start
    require(count == launches + len(reports) and launches == 12 * len(second[0]),
            "incomplete worker recordings")
    meta = dict(authority="diagnostic_only", trusted_verdict_eligible=False, server=worker.SERVER,
                installed=model.R1_CLIENT, model_sha256=model.FROZEN_SHA256, clock=worker_clock.WORKER._asdict(),
                requests=registration.BATCH.registration, worker_cpus=trial_candidate.WORKER_CPUS,
                sources=sources, native_launches=launches, worker_receipts=len(reports), unique_streams=count)
    return groups, second, reports, meta


def score(*, registration=study):
    groups, second, _, meta = acquire(model.read_model(), registration=registration)
    data = grid.collect(groups)
    first = data["votes"], data["native"]
    replay = repeat.evaluate(data["readings"], first, second, clients=grid.CLOCKS, reference="worker")
    original = grid.summarize(data, set(registration.BATCH.studies))
    for unit in ("input_limits", "submissions"):
        require(original[unit] == replay["results"]["original"][unit], "inconsistent worker decisions")
    return dict(**meta, summary=original, control_change=windows.drift(first[1].keys(), first[1], second[1]),
                **replay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", action="store_true", help="export the 256 installed reports as JSON lines")
    schedule = parser.add_mutually_exclusive_group()
    schedule.add_argument("--routing-sum", dest="registration", action="store_const", const=trial_routing_sum,
                          help="use permutation placement and maximum sums")
    schedule.add_argument("--owner-span", dest="registration", action="store_const", const=trial_owner_span,
                          help="use shared owners and shortest spans")
    schedule.add_argument("--ids-steps", dest="registration", action="store_const", const=trial_ids_steps,
                          help="use membership queries and two-step distances")
    schedule.add_argument("--join-pairs", dest="registration", action="store_const", const=trial_join_pairs,
                          help="use batch joins and request pairs")
    schedule.add_argument("--price-flow", dest="registration", action="store_const", const=trial_price_flow,
                          help="use retail charges and shipment balances")
    schedule.add_argument("--depot-zone", dest="registration", action="store_const", const=trial_depot_zone,
                          help="use depot loads and zone crossings")
    schedule.add_argument("--badge-aisle", dest="registration", action="store_const", const=trial_badge_aisle,
                          help="use badge expiry checks and aisle runs")
    schedule.add_argument("--stamp-queue", dest="registration", action="store_const", const=trial_stamp_queue,
                          help="use table checksums and queue peaks")
    args = parser.parse_args()
    registration = args.registration or study
    if args.reports:
        for report in acquire(model.read_model(), registration=registration)[2]:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(registration=registration), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
