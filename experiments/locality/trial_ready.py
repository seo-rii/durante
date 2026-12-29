"""Compare two pinned worker builds on identical input and deadline schedules."""
import argparse
from collections import Counter
import json

from . import (default_model as model, revision, trial_badge_aisle, trial_candidate as candidate,
               trial_deadline_conflicts as conflicts, trial_depot_zone, trial_entry, trial_judge_grid as grid,
               trial_ids_steps, trial_installed, trial_join_pairs, trial_limits, trial_links_grid, trial_owner_span,
               trial_package as package, trial_price_flow, trial_routing_sum, trial_stamp_queue, trial_submissions,
               trial_v15r1 as original)
from .device_votes import AC, TLE
from collect import require


SERVER = "3ac86fcc2f56422f81d31e40d4ac45f9e287da22a39df605d0fd3755329953f5"
SCHEDULES = {
    original.REUSE: original.REUSE_SET,
    trial_links_grid.GROUPS: trial_links_grid.BATCH,
    trial_routing_sum.GROUPS: trial_routing_sum.BATCH,
    trial_owner_span.GROUPS: trial_owner_span.BATCH,
    trial_ids_steps.GROUPS: trial_ids_steps.BATCH,
    trial_join_pairs.GROUPS: trial_join_pairs.BATCH,
    trial_price_flow.GROUPS: trial_price_flow.BATCH,
    trial_depot_zone.GROUPS: trial_depot_zone.BATCH,
    trial_badge_aisle.GROUPS: trial_badge_aisle.BATCH,
    trial_stamp_queue.GROUPS: trial_stamp_queue.BATCH,
}
GROUPS = {group: pair for pair in SCHEDULES for group in pair}
PINS = {
    "stamp-queue-native": {
        0: "fc4cada3e014747fcc7ad39c97ea6071b1ed345c299afc2f43710becf6c86515",
        2: "4ce51b4ca326f6abca8906f37b0ae76b369c9a737922f89dcc38437c16b43d2d",
    },
    "stamp-queue": {
        0: "c18a12a1b326b5b78596977cf35d82db6b7246fe1c673252e3f9206726029590",
        2: "e93c7bcb51857da0707e4188726baadae1373ed504f1196261a1179564a970a4",
    },
    "badge-aisle-native": {
        0: "33e5970ba3e580452d55103c53d2bb676844de5f3056dc11ff0e187ffa9d5341",
        2: "0712b2806d6d491946177732a4d953af7db8038488a2e510ce4729f5772c343d",
    },
    "badge-aisle": {
        0: "bc5d0ae6ae85ae47f776fce103a984669a7bce1306b2a715f3c3c2d200081a3c",
        2: "d07ddd7887c6064397f8fd821120ef49b85e71ec7afb679e97ebe381840f2365",
    },
    "depot-zone-native": {
        0: "66812d583e614a5a46e17ff741ca7ba3664fa66e65719d52221b498c816ceec2",
        2: "78bcc71f3270a91da808173a6aeccea32840921fca0178adad23ffba2c9f39da",
    },
    "depot-zone": {
        0: "413855ed3012443a490f1a76e9c0e6382ec33b5ecdeee0e19c7acfc3d54653a7",
        2: "39e5bf8630787746b697c5c7d569b8197834b278704ae7ca1d23135efc70fac5",
    },
    "price-flow-native": {
        0: "c975d23c11e95788fc5592d6612089825e664de2a6b93c246498180df2965390",
        2: "025dd2cc17c7ae9c2668671c9f2a5163c0916e629180622941a6bad1e0e7a32d",
    },
    "price-flow": {
        0: "797afc64dcf94501a728c18b225a7c27e7aeffb1c8c5dbe63a4fa20d0ef4297a",
        2: "b6760f25ac15bcab52f2099771ba5d32b311da940afddf65cf9393fcf4eaedaf",
    },
    "join-pairs-native": {
        0: "6baac50d22a0d70b3d6866f0a9f179a82f4b958054835048e35101f27f453f34",
        2: "341749df13db41755e795687eab852b44db6a9d3c01b78601f252575d1b3fcec",
    },
    "join-pairs": {
        0: "d930ee39bfaead605785a58f91bae49839fc157a5b1932d53be0424e6899c2fa",
        2: "f4c374f8cb0c125d15d4af05d8ba31e9db0cb3cb6c8cbe358eb8336984b2a2ac",
    },
    "ids-steps-native": {
        0: "e24895ebec3d243dfd0b96eaaba354a97a208d69a7b16e96a6cfd187d0b732eb",
        2: "f1c966964ae7d49b56c302dc22f4265a8a71804b1c67f7ab848d5e6502b0ebb0",
    },
    "ids-steps": {
        0: "c601c648c53b65342f621941a6c8f637d74ac8f047db920e1b5a717b32c3352d",
        2: "68dadb73afe30e5195dc93256f6a5d56a8b211f3c0fea19506826d26c575e5bb",
    },
    "owner-span-native": {
        0: "bd164b36ef4b69785c50b0c7e5d3317609a3090bbbc1da01026e41da9f2caa62",
        2: "4bf50f59e825e11bb976e65fb55b4f54d56a56982c6acd9820e5d7fc8d029c51",
    },
    "owner-span": {
        0: "d8261a5e7cb664c1f9d01fdac2dbf5b3ec87dadce62697947991b5c07cb7e5de",
        2: "1dbf8e16079602e260dd90ddbe78f42bd1fd0d3d4aa9c9f9daf047e3d4d3999d",
    },
    "routing-sum-native": {
        0: "4820d300893f30801737039970dbaa6d4439a6beeef58a7c85bbfc6dcb719bc3",
        2: "f0cf15aca04363d9ef87b5f8c3cd25b9644d82d486ee84a4c0a7a9418ea66ec4",
    },
    "routing-sum": {
        0: "73ae0fe6abd034f993130088f84f7844ddc0ba5823c3e559fd0b7872d5d94e6f",
        2: "59143b63ef4fdaacf7ad1c0cb4411d4fe666c92e06245a326f0bbe724acbfa27",
    },
    "links-grid-native": {
        0: "0525db47b98c7cc639edf9fff4e1621b800f192d0fc79cbf4f7655ab9a5ff416",
        2: "999a07294ed9ac5d7cab7cc7e82ca8ffc6a0fef9106b0ecfa6594f1cfc544de8",
    },
    "links-grid": {
        0: "52c3d848d9e843db332c006b12f41e468e5d8fd684c1d1a304ed324629465e69",
        2: "1d3e51705a0b25d216ec3c95df1a7c8c362d82d3c6397d421f7b6751aa55a939",
    },
    "reuse-native": {
        0: "3697ffee6d4dcaa88cf3eaab1bbd566e7d1155f6b59285c41f1c50c83916ebd6",
        2: "b7fab1fcdc3e779eb8fe2c2751e1e7217131f41835e771eb550fb65cf026f5e4",
    },
    "reuse": {
        0: "5c3b3fd25554299e456856467a9ae443014d673bf3ce88737cfca849eb0bf751",
        2: "c3d3437ea70e858ca32236f40bf350da00df1067444da482f452b4c3e409a964",
    },
}


def read(group, cpu):
    require(group in PINS and type(cpu) is int and cpu in PINS[group], "unregistered target-ready archive")
    data = revision.read(model.HERE / f"ready-{group}-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[group][cpu], "different target-ready archive")
    return data


def schedule(group, cpu):
    if group in original.REUSE:
        return original.schedule(group, cpu)
    require(group in GROUPS and type(cpu) is int and cpu in candidate.WORKER_CPUS,
            "unexpected target-ready schedule or CPU")
    pair = GROUPS[group]
    specs = trial_limits.registered(SCHEDULES[pair])
    return specs if group == pair[0] else trial_installed.alternating(cpu, specs)


def checked(data, group, cpu, seen):
    specs = schedule(group, cpu)
    return package.validate_capture(data, specs, cpu, seen, server=SERVER,
                                    client=model.R1_CLIENT, native=group == GROUPS[group][0])


def acquire(frozen, seen, *, ready):
    groups, sources, reports = recording(frozen, seen, ready=ready, pair=original.REUSE)
    return grid.collect(groups), sources, reports


def native_sources(data):
    return Counter(trial["receipt"]["result"]["cpu_accounting"]["selected_source"]
                   for row in data["rows"] for trial in row["trials"])


def recording(frozen, seen, *, ready, pair):
    """Use one server for both kinds of receipt, sharing only the duplicate check."""
    require(type(ready) is bool and pair in tuple(SCHEDULES) and (ready or pair == original.REUSE),
            "unregistered build or worker schedules")
    batch = SCHEDULES[pair]
    load, verify = (read, checked) if ready else (original.read, original.checked)
    native, measured, reports = [], {}, []
    sources = {"native": Counter(), "metered": Counter()}
    for group in pair:
        for cpu in candidate.WORKER_CPUS:
            data = load(group, cpu)
            rows = verify(data, group, cpu, seen)
            if group == pair[0]:
                native.append(data)
                sources["native"].update(native_sources(data))
            else:
                measured[cpu] = rows
                for row in data["rows"]:
                    result = row["result"]
                    sources["metered"][result["cpu_accounting"]["selected_source"]] += 1
                    reports.append(result["work_measurement"])
    source = trial_entry.server_group(batch, native)
    groups, cost, _ = candidate.project(frozen, {pair[1]: source}, measured)
    require(cost["receipts"] == len(reports), "unmatched ordinary receipts")
    return groups, sources, reports


def transitions(before, after):
    require(before.keys() == after.keys() and before, "different worker schedules")
    labels = {AC: "pass", TLE: "timeout", None: "mixed"}
    changes = Counter((a, after[k]) for k, a in before.items())
    return {name: {dest: changes[a, b] for b, dest in labels.items()} for a, name in labels.items()}


def compare(before, after):
    def decisions(data):
        cells = {k: trial_submissions.reference([v]) for k, v in data["votes"].items()}
        rows = conflicts.initial(set(data["native"]), dict(data, changed={}))
        verdicts, predictions = {}, {}
        for row in rows:
            key = row["program"], row["limit_ms"]
            verdicts[key] = row["native"]
            predictions[key] = [ns > key[1] * 1_000_000 for ns in row["peaks"]["worker"]]
        return cells, verdicts, predictions

    first, second = decisions(before), decisions(after)
    return dict(input_limits=transitions(first[0], second[0]), submissions=transitions(first[1], second[1]),
                submissions_with_changed_prediction=sum(first[2][k] != second[2][k] for k in first[2]))


def score():
    frozen, seen = model.read_model(), set()
    builds, grids = {}, []
    for name, server in (("original", original.SERVER), ("ready", SERVER)):
        data, sources, reports = acquire(frozen, seen, ready=name == "ready")
        grids.append(data)
        builds[name] = dict(server=server, sources=sources, native_launches=sum(sources["native"].values()),
                            worker_receipts=len(reports), summary=grid.summarize(data, set(original.REUSE_SET.studies)))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, client=model.R1_CLIENT,
                model_sha256=model.FROZEN_SHA256, unique_streams=len(seen), builds=builds,
                original_to_ready=compare(*grids))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = original.capture_arguments(parser, parser.add_mutually_exclusive_group(), tuple(GROUPS))
    if args.group:
        batch = SCHEDULES[GROUPS[args.group]] if args.group not in original.REUSE else None
        original.capture(parser, args, verify=checked, batch=batch)
    elif args.reports:
        for report in acquire(model.read_model(), set(), ready=True)[2]:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
