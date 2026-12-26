"""Replay the installed Dispatch worker on the unchanged native and metered schedules."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import (ballots, branch_layout, coverage, credits, default_model as model, drift, keyslots, linehaul,
               rainfall, recency, rectsum, revision, roomkeys, subsetweights, suffixorder,
               trial_installed as installed, trial_limits as limits,
               trial_package as package, trial_projection as projection, trial_startup as startup,
               trial_submissions, trial_worker as worker, worker_clock, xornearest)
from collect import require

SERVER = "e93b228c2c2bbec42c89474f95bb3cb0d4ad080cea0c10dc6c255322a86c529f"
LATER = ("native", "unseen")
PROSPECTIVE = ("prospective-native", "prospective")
BRANCHES = ("branches-native", "branches")
XOR = ("xornearest-native", "xornearest")
CHANGES = ("changes-native", "changes")
KEYSLOTS = ("keyslots-native", "keyslots")
UPDATES = ("updates-native", "updates")
OPERANDS = ("operands-native", "operands")
COMPUTE = ("compute-native", "compute")
REUSE = ("reuse-native", "reuse")
FRESH = limits.Batch("prospective", (limits.replay.districts, limits.replay.hullarea, limits.replay.runlength),
                     limits.replay.PROSPECTIVE,
                     "e5c741768c70dd686f098892ca474a0fc3826871ea9e240f7c2226ce8143d372", {})
LAYOUTS = limits.Batch("branch-layout", (branch_layout,), {"branch-layout": branch_layout.STUDY},
                       "918404d3648bfbf2455c1ddeff69a5bfd8191a53cd06c9576b79c2454420c697", {})
NEAREST = limits.Batch("xornearest", (xornearest,), {"xornearest": xornearest.STUDY},
                       "7515e1b23b4f78e8ec5d6fab04e2c27bf16ea7190b1d339f07c0209a043d57e7", {})
CHANGE_SET = limits.Batch("changes", (linehaul, suffixorder, roomkeys),
                          {"linehaul": linehaul.STUDY, "suffixorder": suffixorder.STUDY, "roomkeys": roomkeys.STUDY},
                          "855eba61f276e92b273b9ca34f2fce3d52e83ab63cf1c53ab14ee25f4229ac22", {})
SLOT_SET = limits.Batch("keyslots", (keyslots,), {"keyslots": keyslots.STUDY},
                        "235f7f72f56551966235c80e18de9038901f21b63e6b20e6b674d8cc814864f3", {})
UPDATE_SET = limits.Batch("updates", (rainfall, credits), {"rainfall": rainfall.STUDY, "credits": credits.STUDY},
                          "fef2151c11e5813c2fee02c426fdbc5ae561ad59aeffd579945648b3487216b2", {})
OPERAND_SET = limits.Batch("operands", (drift, coverage), {"drift": drift.STUDY, "coverage": coverage.STUDY},
                           "ec0df9725ba79cfff5f0e8d64ada4fc5946b73a1ef682623d4f5e22bed0ca32b", {})
COMPUTE_SET = limits.Batch("compute", (ballots, rectsum), {"ballots": ballots.STUDY, "rectsum": rectsum.STUDY},
                           "c54e4d126ccba39f3e77381e27ff84b1969bd2f79c5e66866e010a12377e601d", {})
REUSE_SET = limits.Batch("reuse", (recency, subsetweights),
                         {"recency": recency.STUDY, "subsetweights": subsetweights.STUDY},
                         "5c2aa28244c432f0668fa79abd7ab0d56a83d99a06ed7b3c1aa0bee524793d0b", {})
PAIRS = ((LATER, package.BATCH), (PROSPECTIVE, FRESH), (BRANCHES, LAYOUTS),
         (XOR, NEAREST), (CHANGES, CHANGE_SET), (KEYSLOTS, SLOT_SET), (UPDATES, UPDATE_SET),
         (OPERANDS, OPERAND_SET), (COMPUTE, COMPUTE_SET), (REUSE, REUSE_SET))
TRANSFERS = {key: batch for names, batch in PAIRS for key in names}
NATIVE = tuple(names[0] for names, _ in PAIRS)
ORIGINAL = (*LATER, *installed.GROUPS)
GROUPS = (*ORIGINAL, *(key for names, _ in PAIRS[1:] for key in names))
PINS = {
    "reuse-native": {
        0: "10839c32b7a4b0c87a05be68a2790fc582b5b306513e472656d8db9c8f7add2a",
        2: "56fb6977dec0cf40bb84a61fb793a8c41746cc5ce250e006480ef5589a64e964",
    },
    "reuse": {
        0: "64bb9ccc7f576c5a0c929e72031da4fca1bcce1410b190632d05467bdb277ff8",
        2: "0df46d2a598aeeb3ce7aa7590c097678ac6ba12d0d11b074abc617868c5e5943",
    },
    "compute": {
        0: "5a5192b590a70f923d106986ddd41e1f6453fa9c3c8bd3b17a9be842f87cfba1",
        2: "572da47838f663afe44fe66e71e21e4ad368e447088e7ef9fc725b1f12d2d361",
    },
    "compute-native": {
        0: "54c4be17203003f24d83d7129291f33358212cc8ac354699169bf5b4be3b45ce",
        2: "ffdba03384a62864bd9ac568c7eaf38d6f3c7cc7edac81ad9b92e3b81bbace6a",
    },
    "operands-native": {
        0: "62b5e5188edf01c0473690c4e366ec5df4c9ba9364906bf544de80453b35d968",
        2: "0087350a98afa797493f311ea018b4673d962727e9a5c729e76a34f717df54d2",
    },
    "operands": {
        0: "685d681b2df4b663ad5dd28ab058d3756a58fcf7fa5a46fa7ad91a1faa1b3960",
        2: "94e0d04e5cd0e51e0e146d2604ee89b72282932917604d051bab142be03529ac",
    },
    "updates-native": {
        0: "9ad4ba94dec7afd9da7730fc43587c8c43814a80e8d3069f7af5442229aecc8f",
        2: "4469ec0990662fab3d68fa0625799e3d1c1445a8152cbadc616d5ded0a26e955",
    },
    "updates": {
        0: "465354fbc651cd637cb81b4299c09639d063790a8a5e6f1f7fdd921ca3f39dbc",
        2: "b9202d03287d7f28624b8f9d58c5051f75270055547ceff1cdbd7e2ee2c9cb1b",
    },
    "keyslots-native": {
        0: "8dab8552d2fe0c5935de8e9cf680ac92b2c5b920627dfe8b9fc47b4bfb93f626",
        2: "fc390ef5b0be39b33ca9c73ce103e27429e10a240f33fcd29882045a9a282ccd",
    },
    "keyslots": {
        0: "ada4947edd4b47011d23f7fc0b1506bc9973ae6966f546bdc2275fd9bce70164",
        2: "84aab332aa79182502db4ed77f5cb90b1b7bcc6c6196a8b644ccc5944699011e",
    },
    "changes-native": {
        0: "078ca058f420f144148774afdf2e5a7dcc697d749a06fa6cdbf3c3f5d1787a9b",
        2: "ea76b06d986d20728f7e8e0fa3d000a721251c1573527b3e368d3bf8392eba7d",
    },
    "changes": {
        0: "1e2d71804ec3d8f47b9faf19b86e33798ab7cdcd905d6f2e985063d552b22f61",
        2: "65f873ecc2d1a17d6af5d5dab57d26e5fd8a86dd116d4161472fd45f080d82ed",
    },
    "xornearest-native": {
        0: "bf3e51d210ff6610bd63fdf90330b40b30eb1c044e1669ce70edc16a4a8e8063",
        2: "4491344757b2353eed108e4a81fed0590db73969774c0ab5c10a2458ba5426be",
    },
    "xornearest": {
        0: "babd4d8d85bc8586a7f394048cf6fc8d35e5c58dbc4788110d0401f18559ba74",
        2: "41a2ce6a2b4299ed04fd0aec273d5988ddd5dc98748c4868f6b0ca1520491999",
    },
    "branches-native": {
        0: "e9a41ff233a64459a45a025b1678d05db1ae9602f6aec3cd7bbbfcc4e1ca3195",
        2: "8257d7e782695ab40a758104d227fc757ecb1efcca5b8a8843631dad2957ea97",
    },
    "branches": {
        0: "cbd59cbd85e172019b5d88bb27179d6d379155b639660a3fe2843dc11f4de2ea",
        2: "81a441db8c452f2955abdc38b2c438051b0e1615045e3b71ab419daed9f4aab5",
    },
    "prospective-native": {
        0: "9540df4e4f87417edf589cab43770278771ed49926f3ff9f239cb85cc08228ca",
        2: "d26c15bebb60c562a18bf812e0c13bbf916c8d8fa8ce99778390f871caeced52",
    },
    "prospective": {
        0: "f23477812beeb123b13a516dca351b09c9c38609b41f89e92651249702c1a0b3",
        2: "b57a3075c136816db268c107ec9446bb018d4be5ad06f790bbb33b8021932f1d",
    },
    "native": {
        0: "05b3bd74ed937bd6f1184a75fd9d3d367f60692dccec1f73a21267914e7fa5e6",
        2: "f1b355ceb2efd172432cd5c8c94d2b04e92af0e57bc2d8816c4611b7145b8c03",
    },
    "unseen": {
        0: "02303330d2766fe15b205024fffc247f8fb0602d101b677d33581e31eaf93371",
        2: "1fdb58c269b81c518c360d36d83fc48767d78bb4cefdefa08d50ceed6c98486a",
    },
    "original": {
        0: "b1c87772247f8837983edb91981f46a472dc80dcd064265d621f3fdee5d84a32",
        2: "8d8b2b44021e224d9e8d857aee5d05a2e11c5d8589564dd6ced0d8b01e3239c3",
    },
    "trial": {
        0: "ac3f463e3dbab11ebf5639d67e4cf6994fdff217c0a8d441961b276e8bd2445d",
        2: "3a95d9593dc2c7acbd95a7c2450b1976faea4d63ecd4f5eac05c8eb3d3e0dbd0",
    },
    "extension": {
        0: "b68fb5d91de4df247ab6733f35db8a0d06124e7d45f7cae282b70c92a32339f4",
        2: "5b2409f6149db152ca34d5d884924c3e8de06199974f740e9f7f96281c549783",
    },
    "holdout": {
        0: "6067534a7725bba8577f299a3d40437821cfe1dc013882187e97647427c338b1",
        2: "a173d5e0d9f9a18fca648d7cbccac50025e3bd4258b30cd76192ad262f3c1ec7",
    },
    "arithmetic": {
        0: "e9eed67125b60f873f8f2f92030cc939bc2f2fb60a9a559f368973264d19a820",
        2: "1aa0e4bea6c96889c749334bcfd5d7199f3b8b27ce648060daaa7d8b54010f4c",
    },
    "access": {
        0: "7ee407b475e8799cbb4683311fd5b659f10791242f41f3a8a9546080637fb0cc",
        2: "203b9ede106408b9abe3175b070cca109c7fe2a3bf2055f6613f5cec5303f99b",
    },
    "transfers": {
        0: "f04bea87c46c1f0eb55f460cf6b1283aaf0b0fcbfaea253e00e5ec6a2ea2e833",
        2: "05a9bd8586d564c062763d63892c4d7861b67e4bc654d0430d357e17832bc39a",
    },
    "arrays": {
        0: "b8ba9be6a0aade7d3b81a554afdfb09966250e677415542285177e438fa783e7",
        2: "e3eccca21238c7be02fd647029af2a8683219e330084fc86fc7cb3007d3112ac",
    },
    "records": {
        0: "0394457af11fe6cdec5d72dd6098ac788d8521816fd8a3f765b4fd321ce9385a",
        2: "535c2f41f0b26a8a6e0466417dda4574a84c68b4cd0cf6b1369027b5e8933473",
    },
    "routes": {
        0: "fa6029272a23e9e9317ff81329eec75d5757207c3a517198a1b9508b1c44cf05",
        2: "e0515ad3c2f19c04df3551a2912b00a3710a0470316a133e01d2aa26fe1d8859",
    },
    "queries": {
        0: "a871c9b02ce52e479507192df1bd2846105e3724093a05885201d84d32611b2b",
        2: "e7c2f71895386eb0c3773b5a0fa9420488e6526ac499c4c1d430c090d2c53de7",
    },
    "lineage": {
        0: "8c225655f321212342da21c5485c14414926c63e01c8a3d8182e40d864a11974",
        2: "f0df2cf187f2bf1a7b189420cd4f1d638cf35a33107bdaeadb62ca486794dfb8",
    },
    "strings": {
        0: "80d36a5fbb19250897db21acb77a48493f409feee89a0206ecd2f74e6cf85cc0",
        2: "4b1849d8402645d4f9a73388e53f02ae60aa6eef6fcda53fe741af9bd5a3a5da",
    },
    "searches": {
        0: "7d8f4e125b5f37a97b1725a099f6e24e1eb3aa9a47d7fce878464c6e6b1507e9",
        2: "725fe87fa8378bd49741dc2aaeef782311ddf94ecb598b01aba332f341166cf5",
    },
    "workloads": {
        0: "7888bd8ea2f94a9df04ec7f371a8e64e968fc257acfa35593cbdc5e1e34d167c",
        2: "03900052b1760b1370a0296ff8be79cef572b3e4feb73672066bb2908f419550",
    },
    "scans": {
        0: "e253a03944dae35446a90c679b5585d68e07696e1915c849e53727cc1319c384",
        2: "b0c4d8456170604ef0f3a3b07d4e7f92329b4956faf55fa81fd5996c8956f2ec",
    },
    "structures": {
        0: "e461c00191f4ce2cc1f5d89a67a7451b909c77952154fd7c73f88e01363b7494",
        2: "03c7f1952f1430e3c90db95e062180815377abf297f3eec4077a970b6a8f99f3",
    },
    "grids": {
        0: "00b65051311e16612c43f716cc31676bced98ad4b10c9921301074feebe6c5ba",
        2: "11e67db482874c039e19fff46741d406f43e92b574371c030fe0ef5c88e17f30",
    },
    "challenges": {
        0: "df84c4d0189a9f75f0f7448f7022a81b993697ad880ea825b35c83d8d9acd7b7",
        2: "32c5047957368d26fd80f0118049ee312b403bc9b2a589b4cb20fe35e69180bd",
    },
    "arrangements": {
        0: "cb953337c22f682d6fba485c0d5784bea3f2a9c7aefcc1ca6e300a5f069ac81f",
        2: "c7c782cbacf38e4be085cab855ac531b3b32eb9a0f3328ebb3dac87eaae5300b",
    },
}


def packets(group):
    if group in TRANSFERS:
        return limits.registered(TRANSFERS[group])
    return installed.enrolled(installed.selected(group, False))


def prepare(path, group):
    """Store each request once, including for groups with multiple registered batches."""
    specs = packets(group)
    batches = (TRANSFERS[group],) if group in TRANSFERS else installed.GROUPS[group]
    write_requests(path, batches, specs)


def write_requests(path, batches, specs):
    with path.open("xb") as output:
        for batch in batches:
            rows = limits.generate(output, batch)
            require(model.fingerprint(rows) == batch.registration, "different ordinary registration")
    limits.check(path, specs)


def schedule(group, cpu):
    require(type(cpu) is int and cpu in worker.CPUS, "unexpected receipt CPU")
    specs = packets(group)
    return specs if group in NATIVE else installed.alternating(cpu, specs)


def checked(data, group, cpu, seen):
    return package.validate_capture(data, schedule(group, cpu), cpu, seen, server=SERVER,
                                    client=model.R1_CLIENT, native=group in NATIVE)


def read(group, cpu):
    require(group in GROUPS and group in PINS and type(cpu) is int and cpu in worker.CPUS
            and cpu in PINS[group], "unregistered v15r1 archive")
    data = revision.read(model.HERE / f"v15r1-{group}-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == PINS[group][cpu], "different v15r1 archive")
    return data


def captures(groups):
    """Check the order, all repeats and response uniqueness across the requested archives."""
    require(PINS.keys() == set(GROUPS)
            and all(set(PINS.get(group, {})) == set(worker.CPUS) for group in groups),
            "incomplete v15r1 registration")
    seen = set()
    for group in groups:
        for cpu in worker.CPUS:
            data = read(group, cpu)
            yield group, cpu, data, checked(data, group, cpu, seen)


def measurements(*, unseen_only=False):
    """Reproduce the original installed comparison without adding later validation cases."""
    native, reports = [], []
    history = {cpu: [] for cpu in worker.CPUS}
    unseen = {cpu: [] for cpu in worker.CPUS}
    for group, cpu, data, work in captures(LATER if unseen_only else ORIGINAL):
        if group == "native":
            native.append(data)
        else:
            rows = unseen if group == "unseen" else history
            rows[cpu].extend(work)
            reports.extend(row["result"]["work_measurement"] for row in data["rows"])
    return native, history, unseen, reports


def viewer_groups():
    """Pair raw and projected times from the same first installed report on each CPU."""
    frozen = model.read_model()
    native, historical, unseen, _ = measurements()
    sources = dict(projection.history(frozen), unseen=package.direct_group(native, frozen))
    startup.disjoint(sources.values())
    measured = {cpu: historical[cpu] + unseen[cpu] for cpu in worker.CPUS}
    groups, _ = projection.installed_groups(sources, measured, frozen, client=model.R1_CLIENT)
    return package.with_contrasts(groups, sources)


def outside_bands(timings):
    """Count errors where moving the estimate by a fixed factor cannot change the decision."""
    result = {}
    for factor in (130, 200):
        pairs = []
        for ns, limit, target in timings:
            if ns * factor <= limit * 100:
                pairs.append((target, limits.votes.AC))
            elif ns * 100 > limit * factor:
                pairs.append((target, limits.votes.TLE))
        result[str(factor)] = limits.votes.tally(pairs)
    return result


def changes(before, after, clocks, *, clients=("v15", "v15r1"), previous_clocks=None):
    """Count corrections and regressions on identical held-out votes using each CPU's first report."""
    if previous_clocks is None:
        previous_clocks = clocks
    require(before.keys() == after.keys() == clocks.keys() == previous_clocks.keys(), "different comparison folds")
    totals = {cpu: Counter(corrected=0, regressed=0, still_wrong=0, still_correct=0) for cpu in worker.CPUS}
    problems = defaultdict(Counter)
    old_client, new_client = clients
    require(old_client != new_client, "duplicate comparison client")
    timings = {client: {cpu: [] for cpu in worker.CPUS} for client in (old_client, new_client)}
    for key, group in after.items():
        previous = before[key]
        require(previous["specs"] == group["specs"] and previous["cells"] == group["cells"],
                "different comparison targets")
        old_clock, clock = previous_clocks[key][1], clocks[key][1]
        for (i, ms), cell in group["cells"].items():
            target = trial_submissions.reference([cell])
            if target is None:
                continue
            spec = group["specs"][i]
            problem = spec["problem"]
            limit = ms * projection.MS
            for cpu in worker.CPUS:
                index = problem, spec["label"], cpu
                old_ns = old_clock.project(*previous["samples"][index][0], ticks=model.TICKS)
                new_ns = clock.project(*group["samples"][index][0], ticks=model.TICKS)
                timings[old_client][cpu].append((old_ns, limit, target))
                timings[new_client][cpu].append((new_ns, limit, target))
                old, new = old_ns > limit, new_ns > limit
                timeout = target == limits.votes.TLE
                if old == new:
                    outcome = "still_correct" if new == timeout else "still_wrong"
                else:
                    outcome = "corrected" if new == timeout else "regressed"
                    problems[problem][f"{outcome}_cpu{cpu}"] += 1
                totals[cpu][outcome] += 1
    bands = {client: {cpu: outside_bands(rows) for cpu, rows in readings.items()}
             for client, readings in timings.items()}
    return dict(by_cpu=totals, changed_problems=dict(sorted(problems.items())), outside_bands=bands)


def follow_errors(errors, after, clocks, clients):
    """Keep the original worst case and CPU fixed even if it drops out of the new top five."""
    old_client, new_client = clients
    groups = {problem: key for key, group in after.items() for problem in group["panels"]}
    rows = []
    for row in errors:
        problem, label, cpu = row["problem"], row["label"], row["cpu"]
        key = groups[problem]
        group = after[key]
        readings = group["observed"][problem, label]
        target = next(r["target_x2"] for r in readings if r["cpu"] == cpu)
        require(target == row["target_x2"], "different outlier reference")
        sample = group["samples"][problem, label, cpu][0]
        revised = clocks[key][1].project(*sample, ticks=model.TICKS)
        rows.append(dict(problem=problem, label=label, cpu=cpu, target_x2=target,
                         **{f"{old_client}_ns": row["projected"], f"{new_client}_ns": revised}))
    return rows


def compare(before, after, clocks, *, clients=("v15", "v15r1"), arms=("installed", "installed"),
            previous_clocks=None):
    """Installed runs have separate archives. Paired direct runs share one panel with two arms."""
    old_client, new_client = clients
    if previous_clocks is None:
        previous_clocks = clocks
    transitions = changes(before, after, clocks, clients=clients, previous_clocks=previous_clocks)
    old_arm, new_arm = arms
    old = projection.evaluate(((g, previous_clocks[k]) for k, g in before.items()), old_arm)
    new = projection.evaluate(((g, clocks[k]) for k, g in after.items()), new_arm)
    for cpu, counts in transitions["by_cpu"].items():
        for result, field in ((old, "regressed"), (new, "corrected")):
            stats = result["decisions"][f"projected_cpu{cpu}"]
            require(stats["n"] == counts.total() and stats["correct"] == counts[field] + counts["still_correct"],
                    "different held-out decisions")
    return {old_client: old, new_client: new, "changes": transitions,
            "prior_outliers": follow_errors(old["largest_errors"], after, clocks, clients)}


def score(*, unseen_only=False):
    frozen = model.read_model()
    native, historical, unseen, _ = measurements(unseen_only=unseen_only)
    prior_native, prior_meter, _ = package.measurements()
    result = dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                  server=SERVER, client=model.R1_CLIENT, model_sha256=model.fingerprint(frozen),
                  clock=worker_clock.WORKER._asdict())
    # Change only the native reference. On each server both installations
    # are scored against exactly the same targets and deadline grid.
    current = package.direct_group(native, frozen)
    prior = package.direct_group(prior_native, frozen)
    require(prior["specs"] == current["specs"], "different native reference requests")
    for name, group in (("unseen", current), ("prior_native", prior)):
        source = dict(unseen=group)
        control, old_cost = projection.installed_groups(source, prior_meter, frozen)
        revised, cost = projection.installed_groups(source, unseen, frozen, client=model.R1_CLIENT)
        if name == "unseen":
            references = dict(prior_native=prior["cells"], unseen=current["cells"])
            result["deadline_overlap"] = {
                client: package.compare_targets(group["specs"],
                                                projection.project(runs["unseen"], "installed", worker_clock.WORKER),
                                                references)
                for client, runs in (("v15", control), ("v15r1", revised))
            }
        result[name] = dict(acquisition=dict(v15=old_cost, v15r1=cost),
                            native_server=SERVER if name == "unseen" else package.SERVER,
                            native_launches=len(group["cells"]) * 6,
                            frozen=compare(control, revised, dict(unseen=package.FROZEN_CLOCKS)))
    if unseen_only:
        return result

    # Recreate the original Writeback folds. No installed report or later
    # native vote enters calibration, and the public clock must match exactly.
    history = projection.history(frozen)
    startup.disjoint([*history.values(), current])
    full, omitted = projection.calibrate(history, frozen)
    require(full == package.FROZEN_CLOCKS, "different frozen clocks")
    old, old_cost = projection.historical_receipts(history, frozen)
    new, cost = projection.installed_groups(history, historical, frozen, client=model.R1_CLIENT)
    result["history"] = dict(acquisition=dict(v15=old_cost, v15r1=cost),
                             cross_validation=compare(old, new, omitted),
                             frozen=compare(old, new, dict.fromkeys(new, full)))
    return result


def capture_arguments(parser, action, groups):
    action.add_argument("--prepare", type=Path)
    action.add_argument("--check", type=Path)
    action.add_argument("--pack", type=Path)
    action.add_argument("--reports", action="store_true", help="emit all validated v15r1 reports as JSONL")
    parser.add_argument("--cpu", type=int, choices=worker.CPUS)
    parser.add_argument("--group", choices=groups)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.prepare or args.check or args.pack:
        if not args.group:
            parser.error("supply --group for capture")
    elif args.group or args.cpu is not None or args.requests or args.archive:
        parser.error("unexpected capture arguments")
    return args


def capture(parser, args, *, verify, batch=None):
    if args.prepare:
        if args.cpu is not None or args.requests or args.archive:
            parser.error("--prepare needs only a group and a new packet file")
        if batch is None:
            prepare(args.prepare, args.group)
        else:
            write_requests(args.prepare, [batch], limits.registered(batch))
        return
    if args.cpu is None:
        parser.error("supply --cpu with --check or --pack")
    if args.pack:
        if not args.requests or not args.archive or args.archive.exists():
            parser.error("--pack requires --requests and a new --archive")
    elif args.requests or args.archive:
        parser.error("use --requests and --archive with --pack only")
    specs = packets(args.group) if batch is None else limits.registered(batch)
    limits.check(args.check or args.requests, specs)
    if args.pack:
        with args.pack.open("rb") as stream:
            meta, *rows = map(model.decode_report, stream)
        data = dict(meta=meta, rows=rows)
        verify(data, args.group, args.cpu, set())
        revision.write(args.archive, data)
        print(json.dumps(dict(sha256=model.fingerprint(data), rows=len(rows))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--unseen", action="store_true", help="score just the 72 later cases on both native references")
    args = capture_arguments(parser, action, GROUPS)
    if args.group:
        capture(parser, args, verify=checked)
    elif args.reports:
        for report in measurements()[3]:
            print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(score(unseen_only=args.unseen), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
