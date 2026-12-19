"""Recheck earlier programs with a fixed client and the same child timer."""
import argparse
from collections import Counter
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path

from . import (barriers, buffer_ops, chases, columns, copies, default_model as model, fanout_clock, forwarding_clock, fp_units_clock,
               gates, gather, int_units, issue, pockets, revision, ribbons, scatter, seasons, spokes, stages, sweeps_clock, tiered, touches,
               trial_clock as clock,
               trial_replay as replay, walk_measure as trial)
from collect import require


@dataclass(frozen=True)
class Campaign:
    name: str
    candidate: str
    groups: dict
    pins: dict
    fresh_native: frozenset[str] = frozenset()

    def studies(self):
        panels = {name: study for group in self.groups.values() for name, study in group.items()}
        require(len(panels) == sum(map(len, self.groups.values())), "reused program in replay")
        return panels


CONTROLS = dict(sweeps=sweeps_clock.STUDY, fanout=fanout_clock.STUDY, forwarding=forwarding_clock.STUDY)
GROUPS = dict(**clock.PANELS, extension=replay.EXTENSION, controls=CONTROLS)
PHASE = Campaign("phase", trial.PHASE, GROUPS, {
    0: "64f433b5ea5dd658d7f688f89b104d4b4ec168ee4e43334ccff6ff92a0d7b06c",
    2: "5132429b2c03c797d3129f0880c6a6ec67dd80be4c9d6111588ea22a39e19e39",
})
ARITHMETIC = Campaign("arithmetic", trial.ARITHMETIC, dict(
    **GROUPS, holdout=replay.HOLDOUT, floating=dict(fp_units=fp_units_clock.STUDY)
), {
    0: "c650756cc27c5784ac53b37c88223fed3633ba845bccf47b4754f5be49248190",
    2: "60781e73d608d2097b30a472e50b5583be324a5975ca7772c7e0c3983887994f",
})
FEEDBACK = Campaign("feedback", trial.FEEDBACK, dict(
    **ARITHMETIC.groups, arithmetic=replay.ARITHMETIC
), {
    0: "875e8e09cd09e752e8f2b5ab3b8db5a45aa388873325cec9849ede94e120f3b7",
    2: "1ac3f2a5b005338968eccd950cbe05d73c0eae5168dbdcac8105312c07796447",
})
ROTATION = Campaign("rotation", trial.ROTATION, dict(
    **FEEDBACK.groups, integer=dict(int_units=int_units.STUDY), sequences=replay.SEQUENCES,
    sustained=replay.SUSTAINED, complexity=replay.COMPLEXITY, thresholds=replay.THRESHOLDS
), {
    0: "c3ee7fa9615ae6990c59a37fdfbc9ad324ef9a4e6c7a6006bd9a2804290cbcf0",
    2: "cf939fe42b2cccdf986205b5526bf5ed998c6505fb2552b239bab40929620fd4",
})
SYSTEM = dict(buffer_ops=buffer_ops.STUDY, touches=touches.STUDY)
DISPERSION = dict(scatter=scatter.STUDY)
TRAFFIC = Campaign("traffic", trial.TRAFFIC, dict(
    **ROTATION.groups, affine=replay.AFFINE, access=replay.ACCESS, system=SYSTEM
), {
    0: "4b2655fac2047f8dbaab1d9aa39414e3859809aae16c3e5057c72bf981238db7",
    2: "418e2432cc50a15c5559fd689ba897ce7f9f45ae6ef206b18e03a803cc3bbd0e",
})
PROBES = dict(gather=gather.STUDY)
FOOTPRINT = Campaign("footprint", trial.FOOTPRINT, dict(
    **TRAFFIC.groups, transfers=replay.TRANSFERS, dispersion=DISPERSION
), {
    0: "de4ff125cb3f37fcea2f1dae6a4ee89e41df14c23ad94ca230a828eefd62c1fe",
    2: "9825878f78d2f70c00e3b3aeaef212051e769a3d5dc3c3ffa934a536d1be1f48",
})
CHAINS = dict(chases=chases.STUDY)
OVERLAP = Campaign("overlap", trial.OVERLAP, dict(
    **FOOTPRINT.groups, arrays=replay.ARRAYS, probes=PROBES
), {
    0: "0fea64662ea3ef7368dadddacd50e75418cb26ecf9170ce841b6006893b33c73",
    2: "e423f637a75e37b5be9a898de4afac84631d8c25a8a575d4896fa8509a81f6f3",
})
POINTERS = dict(spokes=spokes.STUDY)
DEPTH = Campaign("depth", trial.DEPTH, dict(
    **OVERLAP.groups, records=replay.RECORDS, chains=CHAINS
), {
    0: "08eb0549f9c745a2cb5b5bae5b86f9f7b765c437801df0c362bc776f28874ca9",
    2: "896e8c4c6327cdca4b2b52a1f93899feaceec763b8c08f224d823280812c30fa",
})
CURSORS = Campaign("cursors", trial.CURSORS, dict(
    **DEPTH.groups, routes=replay.ROUTES, pointers=POINTERS
), {
    0: "ae61d87c25707542fa618fe5ca7ef7fd1c72864ce79cb3c97276ca1a0b1754a1",
    2: "a087afb5ec680585449b58561616130ec4af7f657e3dae0865297019fad57bd5",
})
SUBSETS = dict(pockets=pockets.STUDY, ribbons=ribbons.STUDY)
RESIDENT = Campaign("resident", trial.RESIDENT, dict(
    **CURSORS.groups, queries=replay.QUERIES
), {
    0: "ca179377c32f4f97a88a33f94a2f6ee5f67312e91feaf6d0646350dc2be331f5",
    2: "02029386f95252e6bf2171a1bdbe790752f86d73b27099a8366f62a026988bfd",
})
TRANSITIONS = dict(seasons=seasons.STUDY)
RECURRENCE = Campaign("recurrence", trial.RECURRENCE, dict(
    **RESIDENT.groups, lineage=replay.LINEAGE, subsets=SUBSETS
), {
    0: "cc145f192736dda24c0e9fb0e199a71be08c203b65afd690a7ab4a2524fad30c",
    2: "ad83e0b6b2e4c52fdcedd382fa12dd8d1f6793c9c106bddd16499abf3f3f6f13",
})
GUARDS = dict(barriers=barriers.STUDY, columns=columns.STUDY)
TRAVERSAL = Campaign("traversal", trial.TRAVERSAL, dict(
    **RECURRENCE.groups, strings=replay.STRINGS, transitions=TRANSITIONS
), {
    0: "d67d37519a1265006dfdbfeccec8b0aa3f0280cc16fc360dd280062c6e9e4bb2",
    2: "abf0db7bf11c1cb7e7bfa2e7ef2545d8dce13aa57376838a7e6b25ad86d13b43",
})
LAYOUT = Campaign("layout", trial.LAYOUT, dict(
    **TRAVERSAL.groups, searches=replay.SEARCHES, workloads=replay.WORKLOADS, guards=GUARDS
), {
    0: "6fce9afdd4e7aac71cbe52c1ec000f0dc7e53366810a13dc5488df611efad7ec",
    2: "5f8deab46332fec05cd6fcbd37a44afda789afca8ee3f44b0013f8cc75b5cb83",
})
ADDRESS = Campaign("address", trial.ADDRESS, dict(
    **LAYOUT.groups, scans=replay.SCANS
), {
    0: "d019a3dc672e8cde8d1bd713680f1b0ec1624aba36f407f4a3f0e082ca005438",
    2: "2838f6f0f62c8cef25adfebf4bc2082a109fb98efa8d99a12759acd20953ed12",
})
BRANCHES = Campaign("branches", trial.BRANCHES, dict(
    **ADDRESS.groups, structures=replay.STRUCTURES
), {
    0: "ccd2acc25df70318fd4861f458c9180af0aa547dbb9a3070bd2188fe2e4ebc75",
    2: "259938ab7ceae6f0a4fad52ba94e797e022d65da234f151e79a10a9dd078458a",
})
# These studies compare instruction patterns in a single binary. Do not
# derive cross-compiler pairs when a later campaign replays them.
PATTERNS = dict(copies=copies.STUDY, gates=gates.STUDY, issue=issue.STUDY, stages=stages.STUDY,
                tiered=tiered.STUDY)
WRITEBACK_GROUPS = dict(
    **BRANCHES.groups, grids=replay.GRIDS, challenges=replay.CHALLENGES, patterns=PATTERNS
)
# Only development finished before the kernel update. Rerun the original
# native schedule alongside both meters for every remaining group.
WRITEBACK = Campaign("writeback", trial.WRITEBACK, WRITEBACK_GROUPS, {
    0: "83a97ee5f2b53bb899ab4a04b188e842846ed811b16e30a0b6e1efeb7e64e435",
    2: "f51604af47820b040dc52d827800e5ab52deb367cb85db3d31a067d0a48495dd",
}, fresh_native=frozenset(WRITEBACK_GROUPS) - {"development"})
EXTRA_CONTROLS = dict(integer=dict(int_units=int_units.STUDY), system=SYSTEM, dispersion=DISPERSION,
                      probes=PROBES, chains=CHAINS, pointers=POINTERS, subsets=SUBSETS,
                      transitions=TRANSITIONS, guards=GUARDS, patterns=PATTERNS)
STEP_DIGEST = "1f616e22b5c12ff915f9ab57943f3f7b4bc1339903ca3de03e7aa03182d527c4"


def metered(study, campaign=PHASE, *, include_native=False):
    paired = replay.paired(study, campaign.candidate)
    return replace(paired, isolated_timer=True, schedule=study.schedule if include_native else paired.schedule)


def capture(cpu, driver, clients, directory, campaign):
    """Preserve each completed panel separately as well as the full acquisition."""
    require(cpu in trial.CPUS and os.sched_getaffinity(0) == {cpu}, "pin one capture CPU")
    directory.mkdir()
    result = {}
    with trial.timer_owner():
        for key, studies in campaign.groups.items():
            for name, study in studies.items():
                require(name not in result, "reused program in replay")
                sample = metered(study, campaign, include_native=key in campaign.fresh_native)
                path = directory / (name + ".json.gz")
                sample.capture(cpu, driver, clients, path)
                data = revision.read(path)
                sample.checked(data, cpu, study.plan(), model.read_model())
                result[name] = data
    return result


def read(cpu, campaign=PHASE):
    require(cpu in campaign.pins, "unregistered capture CPU")
    data = revision.read(model.HERE / f"{campaign.name}-replay-cpu{cpu}.json.gz")
    require(model.fingerprint(data) == campaign.pins[cpu] and data.keys() == campaign.studies().keys(),
            "different replay capture")
    return data


def references(key, cpu, campaign=PHASE):
    """Native times have to come from the stand-alone child timer in both groups."""
    if key in clock.PANELS:
        source = clock.read(key, cpu)
        checked = clock.validate(key, source, cpu)
        return {name: (source["meta"], times["timer"]) for name, times in checked.items()}
    result = {}
    for name, study in campaign.groups[key].items():
        archive = revision.read(study.archive)
        require(study.isolated_timer and model.fingerprint(archive) == study.digest
                and len(archive) == len(trial.CPUS), "different original acquisition")
        run = archive[trial.CPUS.index(cpu)]
        checked = study.checked(run, cpu, study.plan(), model.read_model())
        result[name] = (run["meta"], {label: rows["native"] for label, rows in checked.items()})
    return result


def join(study, fresh, native, campaign=PHASE):
    """Verify every host, input, answer, arm, repetition and original position."""
    current = metered(study, campaign, include_native=native is None)
    plan = study.plan()
    frozen = model.read_model()
    groups = []
    launches = native_launches = 0
    references = native if native is not None else [None] * len(trial.CPUS)
    for cpu, run, reference in zip(trial.CPUS, fresh, references, strict=True):
        group = current.checked(run, cpu, plan, frozen)
        require(set(group) == set(study.labels()), "different cases")
        meta = run["meta"]
        if native is not None:
            meta, times = reference
            require(group.keys() == times.keys(), "different cases")
            for label, readings in group.items():
                require(not readings["native"], "unexpected native measurement")
                readings["native"] = times[label]
        require(all(meta[k] == run["meta"][k] == fresh[0]["meta"][k] for k in ("machine", "kernel"))
                and cpu == meta["cpu"], "different CPU host")
        expected = Counter(label for label, arm in study.schedule(cpu) if arm == "native")
        for label, readings in group.items():
            require(len(readings["base"]) == len(readings["plus"]) == 2
                    and len(readings["native"]) == expected[label] >= 2, "different repetitions")
            native_launches += len(readings["native"])
            launches += len(readings["base"]) + len(readings["plus"])
        groups.append(group)
    panel = current.score_groups(groups, launches)
    for arm, rows in panel["arms"].items():
        rows["meter_cpu_ns"] = {
            label: sum(t["cpu_ns"] for g in groups for t in g[label][arm]) for label in rows["timings"]
        }
    panel["native_launches"] = native_launches
    return panel


def score(key, captures, campaign=PHASE):
    studies = campaign.groups[key]
    native = None if key in campaign.fresh_native else [references(key, cpu, campaign) for cpu in trial.CPUS]
    panels = {}
    programs = key not in ("controls", "floating") and key not in EXTRA_CONTROLS
    for name, study in studies.items():
        refs = None if native is None else [ref[name] for ref in native]
        panel = join(study, [run[name] for run in captures], refs, campaign)
        if programs and key != "development":
            for arm in panel["arms"].values():
                arm["builds"] = trial.contrasts(arm["timings"], replay.build_pairs(study), choices=True)
        panels[name] = panel
    result = dict(authority="diagnostic_only", candidate=campaign.candidate, launcher="timer", panels=panels,
                  launches=sum(p["launches"] for p in panels.values()),
                  native_launches=sum(p["native_launches"] for p in panels.values()))
    if programs:
        result["aggregate"] = {arm: replay.summary(panels, arm) for arm in ("base", "plus")}
    return result


def registered(campaign=PHASE):
    captures = [read(cpu, campaign) for cpu in trial.CPUS]
    return {key: score(key, captures, campaign) for key in campaign.groups}


def select_campaign(parser):
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--arithmetic", action="store_const", const=ARITHMETIC, dest="campaign",
                         help="include the floating-point changes")
    choices.add_argument("--feedback", action="store_const", const=FEEDBACK, dest="campaign",
                         help="include short loops with an integer result")
    choices.add_argument("--rotation", action="store_const", const=ROTATION, dest="campaign",
                         help="include integer rotate throughput in the same sampler")
    choices.add_argument("--traffic", action="store_const", const=TRAFFIC, dest="campaign",
                         help="include buffer transfers and dispersed first writes")
    choices.add_argument("--writeback", action="store_const", const=WRITEBACK, dest="campaign",
                         help="include deferred observations of split memory updates")
    choices.add_argument("--branches", action="store_const", const=BRANCHES, dest="campaign",
                         help="include register issue, scattered reductions and branch history")
    choices.add_argument("--address", action="store_const", const=ADDRESS, dest="campaign",
                         help="include conditional indices and fixed sparse read offsets")
    choices.add_argument("--layout", action="store_const", const=LAYOUT, dest="campaign",
                         help="replay earlier studies with the fixed sparse-read and selection model")
    choices.add_argument("--traversal", action="store_const", const=TRAVERSAL, dest="campaign",
                         help="replay earlier studies and test range-checked loads")
    choices.add_argument("--recurrence", action="store_const", const=RECURRENCE, dest="campaign",
                         help="replay earlier studies with conditional updates and changing working sets")
    choices.add_argument("--resident", action="store_const", const=RESIDENT, dest="campaign",
                         help="replay earlier studies with record and tree reuse observations")
    choices.add_argument("--cursors", action="store_const", const=CURSORS, dest="campaign",
                         help="replay earlier studies with linked record observations")
    choices.add_argument("--depth", action="store_const", const=DEPTH, dest="campaign",
                         help="replay earlier studies with the dependent load candidate")
    choices.add_argument("--overlap", action="store_const", const=OVERLAP, dest="campaign",
                         help="replay earlier studies with the overlapping lookup candidate")
    choices.add_argument("--footprint", action="store_const", const=FOOTPRINT, dest="campaign",
                         help="include repeated page estimates and predictable comparisons")
    parser.set_defaults(campaign=PHASE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select_campaign(parser)
    parser.add_argument("--capture", type=Path, help="new directory for a single CPU")
    parser.add_argument("--cpu", type=int, choices=trial.CPUS)
    for option in ("base", "plus", "drrun"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    campaign = args.campaign
    params = (args.cpu, args.drrun, args.base, args.plus)
    if args.capture is None:
        if any(value is not None for value in params):
            parser.error("use --capture when collecting new measurements")
        print(json.dumps(registered(campaign), allow_nan=False))
        return
    if None in params or args.capture.exists():
        parser.error("supply --cpu, --drrun, --base, --plus and a new capture directory")
    clients = dict(base=args.base.resolve(), plus=args.plus.resolve())
    runs = capture(args.cpu, args.drrun.resolve(), clients, args.capture, campaign)
    revision.write(args.capture / f"{campaign.name}-replay-cpu{args.cpu}.json.gz", runs)
    print(model.fingerprint(runs))


if __name__ == "__main__":
    main()
