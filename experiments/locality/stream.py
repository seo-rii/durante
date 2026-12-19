"""Cross access step and active footprint at equal work, on the local host."""
import argparse
from functools import cache
from itertools import chain, permutations
import json
import os
from pathlib import Path
import shutil
from statistics import median
from struct import pack
import subprocess
import tempfile

from . import benchmark, default_model as model, revision
from collect import require
from locality_client import sample_positions

HERE = model.HERE
SOURCE = HERE / "stream.S"
ARCHIVE = HERE / "stream.json.gz"
BEFORE = "b03b1003d35f15f5a5944af9ea17d8e338eaed61"
BEFORE_CLIENT = "928ae45f25ec4a738fd037f546fea0fcfce48098cdd7c6c38fcbd11c89bfe010"
BINARY = {"load": "74e0e3c4a58759c3d659db3282e45c537902ee538fb0efc24ed23bc31f079ebb",
          "store": "c1a870128dc0b568126f6efa73f80e57be3a7eeb96e1169eb7061acda3cce800"}
ORDERS = tuple(permutations(("native", "before", "current")))
WORDS = 1 << 23
INSTRUCTIONS = 26 + 16 * WORDS
STEPS = (1, 9, 17, 67, 251, 1023)
FOOTPRINTS = (1 << 12, 1 << 15, 1 << 20, WORDS)


def cases():
    for op in BINARY:
        for words in FOOTPRINTS:
            for step in STEPS:
                # Store count decrements. The last store to word one is
                # in the final pass, at the modular inverse of the step.
                answer = ((words - pow(step, -1, words), 0) if op == "store" else
                          (1, WORDS * (words - 1) & 0xffffffff))
                yield dict(case=f"{op}-{words}-{step}", operation=op, words=words, step=step,
                           expected_sha256=benchmark.sha(pack("<II", *answer)))


def crossover(specs):
    specs = tuple(specs)
    for turn in range(len(ORDERS)):
        for i, case in enumerate(specs):
            for arm in ORDERS[(turn + i) % len(ORDERS)]:
                yield case, arm


def schedule():
    return crossover(cases())


def identity():
    engine = revision.engine()
    return dict(before_source=BEFORE, current_source=model.NEW_SOURCE, before=BEFORE_CLIENT,
                current=engine["client"], core=engine["core"], drrun=engine["drrun"],
                model_sha256=model.FROZEN_SHA256, source_sha256=benchmark.sha(SOURCE.read_bytes()),
                binary_sha256=BINARY.copy(), cases_sha256=model.fingerprint(list(cases())),
                client_options=benchmark.CLIENT, clock=False, aslr_disabled=True)


def build(work):
    files = {}
    for k, op in enumerate(BINARY):
        target = work / f"stream{k}"
        obj = target.with_suffix(".o")
        subprocess.run(["gcc", f"-DSTORE={k}", "-c", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-o", target, obj], check=True)
        require(benchmark.sha(target.read_bytes()) == BINARY[op], "different stream binary")
        files[op] = target
    return files


def capture(args, work, files):
    inputs = {spec["case"]: benchmark.Case(files[spec["operation"]],
              pack("<II", spec["step"], spec["words"] - 1), spec["expected_sha256"], INSTRUCTIONS)
              for spec in cases()}
    return measure(args, work, inputs, identity(), schedule())


def measure(args, work, inputs, meta, order, *, keep_entries=False):
    """Run native and two pinned clients in all six orders on one logical CPU."""
    os.sched_setaffinity(0, {args.cpu})
    tools = dict(before=work / "before.so", current=work / "after0.so", drrun=args.drrun,
                 core=args.drrun.parent.parent / "lib64/release/libdynamorio.so")
    shutil.copyfile(args.before, tools["before"])
    shutil.copyfile(args.client, tools["current"])
    def verify():
        require(bool(int(Path("/proc/self/personality").read_text(), 16) & 0x40000), "use setarch -R")
        require(os.sched_getaffinity(0) == {args.cpu}, "CPU affinity changed")
        require(all(benchmark.sha(p.read_bytes()) == meta[k] for k, p in tools.items()), "wrong stream client")

    verify()
    host = benchmark.overhead.host_identity(args.cpu)
    rows = []
    for spec, arm in order:
        case = inputs[spec["case"]]
        clients = {} if arm == "native" else {"v15": tools[arm]}
        row = benchmark.measure(spec["case"], case, "v15" if clients else "native", args.drrun,
                                clients, False, keep_entries=keep_entries)
        rows.append(dict(row, variant=arm))
    verify()
    return dict(meta=meta, cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"], rows=rows)


def region_counts(writes, reads):
    """Replay sampled page writes, then reads, in the 1024 four-way sets."""
    groups = [{} for _ in range(1024)]
    addresses = regions = evictions = 0
    for write, pages in ((True, writes), (False, reads)):
        for page in pages:
            group = groups[page % len(groups)]
            # True until the first read. That read still counts as new,
            # and later eviction must not also charge a write-only page.
            first_read = group.pop(page, True)
            addresses += not write
            regions += first_read and not write
            group[page] = first_read and write
            if len(group) > 4:
                evictions += group.pop(next(iter(group)))
    return dict(addresses=addresses, regions=regions, write_evictions=evictions)


@cache
def stream_plan():
    # Initialization starts after 12 instructions. The second loop starts
    # after three more, then advances its modular index once per six.
    end = 12 + 4 * WORDS
    fill, visits = [], []
    for pos in sample_positions(INSTRUCTIONS):
        if 12 <= pos < end:
            fill.append((pos - 12) // 4 // 1024)
        elif end + 3 <= pos < end + 3 + 12 * WORDS:
            visits.append((pos - end - 3) // 6)
    return tuple(fill), tuple(visits)


@cache
def stream_regions(op, words, step):
    # Store-only strides up to 32 bytes and reads up to 64 bytes also
    # enter the region history. Check the next iteration's actual delta
    # at wraparound, independently of the nominal step.
    writes, visits = stream_plan()
    pages = []
    for visit in visits:
        index = visit * step % words
        following = (index + step) % words
        if 0 < abs(following - index) * 4 <= (32 if op == "store" else 64):
            pages.append(index // 1024)
    if op == "store":
        return region_counts(chain(writes, pages), ())
    return region_counts(writes, pages)


def score(data):
    require(model.exact_object(data["meta"], identity()), "different stream experiment")
    times = {}
    observations = {}
    for (spec, arm), row in zip(schedule(), data["rows"], strict=True):
        name = spec["case"]
        require((name, arm) == (row["case"], row["variant"]), "different stream schedule")
        require(all(type(row[k]) is int and 0 < row[k] < 2**64 for k in ("cpu_ns", "wall_ns")), "invalid timing")
        times.setdefault((name, arm), []).append(row["cpu_ns"])
        if arm == "native":
            require(row["arm"] == "native" and set(row) == {"case", "arm", "variant", "cpu_ns", "wall_ns"},
                    "unexpected native observation")
            continue
        require(("rep_locality" in row) == (arm == "current"), "wrong REP locality capability")
        require(isinstance(row.get("activity"), dict)
                and row["activity"].get("version") == (2 if arm == "current" else 1),
                "wrong stream activity version")
        work = model.features(row)
        require(work["instructions"] == INSTRUCTIONS and work["movs_bytes"] == work["stos_bytes"] == 0,
                "different stream work")
        require(observations.setdefault((name, arm), work) == work, "unstable stream features")
    prices = model.read_model()
    out = []
    fixed = {}
    for spec in cases():
        name = spec["case"]
        # The two clients can select different instruction positions.
        # At fixed client and operation the same program visits exactly
        # the same blocks. Only sampled motion and its cost may vary.
        for arm in ("before", "current"):
            work = observations[name, arm]
            require(not any(work[k] for k in ("serial_pairs", "parallel_pairs", "changes", "divides", "indirect")),
                    "unexpected stream operation")
            moving = set()
            if arm == "current":
                pages = stream_regions(spec["operation"], spec["words"], spec["step"])
                require(all(work[k] == v for k, v in pages.items()), "different stream page counts")
                moving = {"pressure_x128", "region_fill_x1024", *pages}
            static = {k: v for k, v in work.items() if k not in moving}
            require(fixed.setdefault((arm, spec["operation"]), static) == static, "unrelated counter change")
        old, new = observations[name, "before"], observations[name, "current"]
        out.append(dict(case=name, operation=spec["operation"], bytes=spec["words"] * 4, step_bytes=spec["step"] * 4,
                        native_ns=median(times[name, "native"]), before_ns=model.estimate_ns(old, prices),
                        current_ns=model.estimate_ns(new, prices), pressure_x128=new["pressure_x128"],
                        addresses=new["addresses"], regions=new["regions"], write_evictions=new["write_evictions"]))
    return dict(host=data["model"], launches=len(data["rows"]), inputs=len(out), instructions=INSTRUCTIONS, cases=out)


def run(description, archive, build, capture, score):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--archive", type=Path, default=archive)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--capture", action="store_true")
    op.add_argument("--verify-build", action="store_true")
    for arg in ("client", "before", "drrun"):
        parser.add_argument("--" + arg, type=Path)
    parser.add_argument("--cpu", type=int)
    args = parser.parse_args()
    if args.capture or args.verify_build:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            files = build(work)
            if args.verify_build:
                return
            if args.cpu is None or not (args.drrun and args.before and args.client) or args.archive.exists():
                parser.error("supply --cpu --drrun --before --client and an unused --archive")
            data = capture(args, work, files)
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


def main():
    run(__doc__, ARCHIVE, build, capture, score)


if __name__ == "__main__":
    main()
