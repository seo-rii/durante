"""Run the new UTF-8-compatible inputs through the native Aonohako deadline checks."""
import argparse
import base64
from collections import defaultdict
from dataclasses import dataclass
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import (default_model as model, device_limits as limits, device_votes as votes, long_worker as worker,
               revision, trial_replay as replay, walk_measure as trial)
from collect import require


@dataclass(frozen=True)
class Batch:
    prefix: str
    panels: tuple
    studies: dict
    registration: str
    pins: dict
    deadlines: tuple = limits.LIMITS


TRANSFER = Batch("trial", (replay.border, replay.digits, replay.ranking, replay.islands, replay.range_min),
                 replay.TRANSFER, "76a3ca922ef7f2f6a75e1d79739825653a8a369acaac24cd2e38dde30d44e9a5",
                 {
                     0: "30451a8d919fd3be777b2d12dcbff4b37571a6fa3badee81f4bf5b4363f2ab83",
                     2: "724bf966a8f4434d24cbf053ad275c7721991dcbf3683ff0ca421dd2fafa5a3d",
                 })
EXTENSION = Batch("extension", (replay.echo, replay.bundles, replay.closure), replay.EXTENSION,
                  "af2b450a7ac5d7a6eb3c8387d7c81051d9d5d755393d6a2d38cbe62c89e1097c",
                  {
                      0: "dffdfa9b29a9753f01697408bcc65ccc56c3535d3c952ff12e72bc1de6242019",
                      2: "8dfe4ae59d23ef7283427611835c047d40ced51dc55661de3cf841b01ac01b7b",
                  })
HOLDOUT = Batch("holdout", (replay.skyline, replay.divisor, replay.tiles, replay.radius, replay.reach),
                replay.HOLDOUT,
                "69bdca639272110880914e3754f7623c128380a9671f15d4f8aae5eca75fa5b2",
                {
                    0: "c3a7bd71c912fd7f1b64c43a321f5ad2365922d7bc5c98b45cecf4d45ed416a1",
                    2: "76fa85dc184367521f39d1220eb58768445e8e4a0d7c1980ad987516f30c5339",
                })
ARITHMETIC = Batch("arithmetic", (replay.fraction_pairs, replay.newton), replay.ARITHMETIC,
                   "93b8d39f927421f7cf50062cdbd7c4d101d0d4de4f9abd4f33fdd1ea701ce5b1",
                   {
                       0: "014256025beb30eb1ad90845ad944f992ae3233f1c0cb60fa831b7fb0a45daab",
                       2: "7f89b5bdb932d6deec40131f5f9e655ec4dfe9f5909d48fe1eaf1daa830f41cb",
                   })

SEQUENCES = Batch("sequences", (replay.cargoes, replay.sensors), replay.SEQUENCES,
                  "24d39cd16a1442755fb67d96e0ee76439c6574880d3835b8a01f943237ac5ad5",
                  {
                      0: "6aa00ecc34cc6c59c360f9f8d989b3dddb84eca499698443a075e0fa8c617ae0",
                      2: "ba7868cdbf5bdbcd00de5dbddecbfbd532fe7989ba80c5bece49091dbf4fb0f4",
                  })
SUSTAINED = Batch("sustained", (replay.paths, replay.primes, replay.rolling), replay.SUSTAINED,
                  "0f248a7fa0889794b7cf3a5ea6349031b64ea4815b6fd3cdbe64b3a69d2b993a",
                  {
                      0: "2f78d611e29d125220f21fcf7c11067b665add81d472af764b302afaa8399b55",
                      2: "8ac6a67998ef29b26bb9bc4f8e9af67a4cc74146a03b8a1b2dd1c17106a94610",
                  }, worker.SUSTAINED_LIMITS)

COMPLEXITY = Batch("complexity", (replay.common, replay.connectivity), replay.COMPLEXITY,
                   "de1148dde1974f6c7e1fbe3ce9b254089e03cce31c3e9f200d975f2a763fc563",
                   {
                       0: "0c36af7816d4ee6cef1e88c160a74ed7a8cd45668d002fc620aa61bc57bd0c89",
                       2: "c526baac8215de74fb4bb89bd63ad4ad552c1f708e8868a17e794878e8b3a5a5",
                   }, worker.SUSTAINED_LIMITS)


THRESHOLDS = Batch("thresholds", (replay.thresholds,), replay.THRESHOLDS,
                   "ab9e4fd0f6e5714c95d0ac23167e2e60dfbc9a89ecbe1e6cb52978d70fcdac6a",
                   {
                       0: "1857099287ba80fbdaaa7ffe3f2b67598d994220af87462c9e28d9d391a369cf",
                       2: "952d3bd1bc4a8643821cb325c49e78a22137afd4a18e2ec078eacbd2ea76c94e",
                   }, worker.SUSTAINED_LIMITS)


AFFINE = Batch("affine", (replay.affine,), replay.AFFINE,
               "96549c8abb01132028e4e4da95477177a8ff26e1b3ae8846d7579e3bf3134ba6",
               {
                   0: "2fe2c58672575af2a310ec7954af849da688804b67030cc56206768df0998773",
                   2: "9c9ad21a868c13fad1ea5bf423c8fcf0e3dc4cfe82bc761ac4dc1f2023044da9",
               }, worker.SUSTAINED_LIMITS)

ACCESS = Batch("access", (replay.transpose, replay.paircounts, replay.readcalls), replay.ACCESS,
               "dec6b40065b319a34cf1ae85a9830853f428edd3dcbed31c83f7faae3efc240e",
               {
                   0: "2241c3c323a106a6ddfaacf5500252deda6d9925e90d8062a43b908ff8d75a93",
                   2: "16ca0c658c446f36dc6b1a32bfd8e84a1e8e6e9e0861be641b0f227aab890118",
               })

DENSITY = Batch("density", (replay.colors, replay.spans), replay.DENSITY,
                "428c2ac9bdadf5e487a15c8ca292ba4e1891f95fe10fcfe7655a431be5dccf3a",
                {
                    0: "888628f42b350a2a7458467f9e8bb41db1826836eab161b40188f38b7f2e5c17",
                    2: "7a3fc5e6f7e7250ccc8af0d6e06884a1ccf4c03e2023196bba3df5e3c9104180",
                })

UNSEEN = Batch("unseen", (replay.midrank, replay.routecost, replay.windowmax), replay.UNSEEN,
               "b683dc2eae08446dbf26e03acdd6584cc20fb42d8bd05918a89205518ba2bee2",
               {
                   0: "174e346dd11227f1152d6ccfa17a18999bc8596365a37157edd82ff834dad2fc",
                   2: "b10aede64e6b3d17ad27378a7010ff459f6b63e11a76a649d61f63774f7c1f9f",
               })

# These complete request manifests ran after the worker kernel update.
# Select the expected kernel from the requests, never from a receipt.
WORKER_KERNELS = {batch.registration: "6.1.0-59-cloud-amd64" for batch in (DENSITY, UNSEEN)}

ARRANGEMENTS = Batch("arrangements", (replay.brackets, replay.lanes), replay.ARRANGEMENTS,
                     "b7cea70907ecda61c2d0627aa01a7b37938ffe8528af04a71496df0a585d3af1",
                     {
                         0: "f6fd7de42bbc64b536148f277b7f926ea3e15c3d7f35aa2151c6a574ce21a28d",
                         2: "064dd444cb2c0f2817a71c15a1cefe6592cd2553f4025d8b5d323a9b60ed3408",
                     }, worker.SUSTAINED_LIMITS)

CHALLENGES = Batch("challenges", (replay.inverses, replay.mirrors, replay.opcodes, replay.prefixes),
                   replay.CHALLENGES,
                   "1a7ac40bef39d27e56f621ef406b39d166de14c80b39a168515a131b5cb861d4",
                   {
                       0: "7b652d961f9d58ae0e9697d860c7f587f7bef5396f4409b746a644da9d8e1370",
                       2: "477cccd92a280a8faa8da93f38c1f87e805e9a5b39491bd1e5ac1911f992d1f0",
                   }, worker.SUSTAINED_LIMITS)

GRIDS = Batch("grids", (replay.canvas, replay.packs), replay.GRIDS,
              "86fed75d3c4247d22d26f289024845d91ecfd86b5e91b3b2b795e8cfb307f008",
              {
                  0: "6839443d8ec496052ab9a1861581f527250cdf94281ce1d57ab64e18e1c25240",
                  2: "4059b8a3f8946987791199e001dc4664d5bd200481d7e714f1c38ec2c06be993",
              }, worker.SUSTAINED_LIMITS)

STRUCTURES = Batch("structures", (replay.merges, replay.plots), replay.STRUCTURES,
                   "89324067daee5c4f36e3dce49700123cabf9cc294238c2d120bfb7c38bb57e36",
                   {
                       0: "3e14b41516627c5d49c9c69a31ff3f1a767d179b919af86c24e4b4c84a9cebd2",
                       2: "c04c28a3b8ad945c6ab2ac92b612ec8d70cf08bd36fc2c1ca21434c0ff843282",
                   }, worker.SUSTAINED_LIMITS)

SCANS = Batch("scans", (replay.screens, replay.tickets), replay.SCANS,
             "045242ee99b6a0f7c7a31b01b160ed805f2dc6881e8c866f94f58192093734b7",
             {
                 0: "67af0184617994dbabd23a63e75ee52622f7cf61994fa9868ffe8e3ef52752f7",
                 2: "981a92e7b73fadcb40751450a0b863b337c5f795ce1f7fe35182b6f0af006f8c",
             }, worker.SUSTAINED_LIMITS)

WORKLOADS = Batch("workloads", (replay.choices, replay.bilinear), replay.WORKLOADS,
                 "5ce7ca4bf7c268f08f4944ba986ee146f84dc377cae98ca428ca689fe67638fa",
                 {
                     0: "713558906a8a03bff5f0c8112f1856a722443848e5f9b1baee5c708a6089e01b",
                     2: "98482eb3eeac1e1a595694b62d4d601cd297b3ce5a85121882f107bbc54bf137",
                 }, worker.SUSTAINED_LIMITS)

SEARCHES = Batch("searches", (replay.junctions, replay.substrings), replay.SEARCHES,
                "682c50be38d4be44eb1300c0e05150e97569b001c21016bd0c70f29f41dc5ea7",
                {
                    0: "6f4edb900b3a6329b2c894c692d63c4b11ba39b469e44d07a8a869d0af128fc6",
                    2: "5b81a082f9a30a0756a72e7fdea5580af78908808ddd9470e06b8cf85e89c47f",
                }, worker.SUSTAINED_LIMITS)

STRINGS = Batch("strings", (replay.edits, replay.tails), replay.STRINGS,
                "554c7660afe3c502046f988468f32a174c0d6556934d0caa4f24eb732755281f",
                {
                    0: "c89a7b5347dfca97c98d735782d1fd5f0447f19dadcbc35f3ce749a04425de3a",
                    2: "5e7eb571b0bbbb1f34a27880276f824d6c46967be5ac12789f2eaa5f6385cb29",
                }, worker.SUSTAINED_LIMITS)

LINEAGE = Batch("lineage", (replay.ancestors,), replay.LINEAGE,
                "541b6c458a746d9a67f1f59bbd17bf897cedc1e39cf7f4f500abf8ab3be8d809",
                {
                    0: "84c338dbb047124fe1d8a10a84fddcb2010a4212ebbf19bba0335b642eda6af0",
                    2: "cd415511c7e6c47cf0087dfeb3dd3dcea8dc6951185599d11ec8d7dbd348566b",
                }, worker.SUSTAINED_LIMITS)

QUERIES = Batch("queries", (replay.ledger, replay.tallies), replay.QUERIES,
                "73b96a766000af81ea96ce5eaf25f6a6d1f282cef6393d3e009ab4d236f57a21",
                {
                    0: "c1bad5346b785438bb3176c314b4f6fb75ea6d5be8b78ec4ef39a6d69c396ecd",
                    2: "9dedb5e039ab1572bf14d8ac5802533a685517f0725901380154d375abd5f03d",
                }, worker.SUSTAINED_LIMITS)

ROUTES = Batch("routes", (replay.pursuit, replay.neighbors), replay.ROUTES,
               "492e532bf8bbb12958d1dd868d6961feee975274e21bc8ca85ada170c02d6eb3",
               {
                   0: "a5da011684a1a49523be4465f54e11f09b10189d84c95261e4034da6d4fb56cc",
                   2: "8dd3207ebf3d911f5fdf2ecdaa06698b4ec6c1dc63c573d48252c31eabbaa21f",
               }, worker.SUSTAINED_LIMITS)

RECORDS = Batch("records", (replay.records,), replay.RECORDS,
                "4093a38a8c6a26801442b6913e5c68ad784999e455207e55b7053cbbf5d6a344",
                {
                    0: "241f2de85578dd7ce4a1e44d57cad5d1b85435bc0959e1bbfe3dabe68e6c0e25",
                    2: "86130837c42444345568a0c1c0e5bfc2290e3f71daa39c19a10bab8087c3aa2e",
                }, worker.SUSTAINED_LIMITS)

ARRAYS = Batch("arrays", (replay.epochs, replay.radix), replay.ARRAYS,
               "98b0505a78a915048cc5ad767acbd1f7299cc056b34d5dd395f669fb90187714",
               {
                   0: "e84288d1b8934b1f5e262883cc462a96e2d8adfe6afc0831e3ca1837e6a1ff57",
                   2: "3753f34ae9df1a9d89889daea453810289c845275d76dd56119073a123ec9263",
               })


TRANSFERS = Batch("transfers", (replay.writecalls, replay.visitset, replay.prefilled), replay.TRANSFERS,
                  "7163aab8ad7263ceb26e088cc267935de1ec49cdd06d3f4e8bb58fa676a5e27f",
                  {
                      0: "62bffc38d378a29e6873fb25950f7965f91554ec77d5f68f3a43502b863feab7",
                      2: "7c1b6ea17d5fb117bb682c81b9ee63d632e42e844dee058fb0fe3f3ecb6c3b79",
                  })


def add_batches(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--extension", action="store_const", const=EXTENSION, dest="batch",
                       help="use three additional ASCII panels")
    group.add_argument("--holdout", action="store_const", const=HOLDOUT, dest="batch",
                       help="use the five panels measured after fixing the memory client")
    group.add_argument("--arithmetic", action="store_const", const=ARITHMETIC, dest="batch",
                       help="use two new arithmetic panels")
    group.add_argument("--sequences", action="store_const", const=SEQUENCES, dest="batch",
                       help="use two fresh stream problems")
    group.add_argument("--sustained", action="store_const", const=SUSTAINED, dest="batch",
                       help="use the longer programs and the 16–2048 ms deadline grid")
    group.add_argument("--complexity", action="store_const", const=COMPLEXITY, dest="batch",
                       help="use longer C++ and Rust programs and the 16–2048 ms deadline grid")
    group.add_argument("--thresholds", action="store_const", const=THRESHOLDS, dest="batch",
                       help="compare scanning and preprocessed rank queries on the 16–2048 ms grid")
    group.add_argument("--affine", action="store_const", const=AFFINE, dest="batch",
                       help="compare recurrence implementations on the 16–2048 ms grid")
    group.add_argument("--access", action="store_const", const=ACCESS, dest="batch",
                       help="compare matrix layout, frequency tables and input buffering")
    group.add_argument("--transfers", action="store_const", const=TRANSFERS, dest="batch",
                       help="compare output calls, visited sets and initialization")
    group.add_argument("--arrays", action="store_const", const=ARRAYS, dest="batch",
                       help="compare daily clearing and integer sorting")
    group.add_argument("--density", action="store_const", const=DENSITY, dest="batch",
                       help="compare dense and spaced keys on the 2–256 ms grid")
    group.add_argument("--unseen", action="store_const", const=UNSEEN, dest="batch",
                       help="compare order statistics, shortest paths and sliding windows")
    group.add_argument("--arrangements", action="store_const", const=ARRANGEMENTS, dest="batch",
                       help="compare bracket nesting and path update order")
    group.add_argument("--challenges", action="store_const", const=CHALLENGES, dest="batch",
                       help="compare inverses, palindromes, instruction dispatch and prefixes")
    group.add_argument("--grids", action="store_const", const=GRIDS, dest="batch",
                       help="compare rectangle updates and knapsack solvers")
    group.add_argument("--structures", action="store_const", const=STRUCTURES, dest="batch",
                       help="compare merge queues and rectangle scans")
    group.add_argument("--scans", action="store_const", const=SCANS, dest="batch",
                       help="compare image filters and ticket queries on the 16–2048 ms grid")
    group.add_argument("--workloads", action="store_const", const=WORKLOADS, dest="batch",
                       help="compare subset sums and matrix products on the 16–2048 ms grid")
    group.add_argument("--searches", action="store_const", const=SEARCHES, dest="batch",
                       help="compare spanning trees and substring searches on the 16–2048 ms grid")
    group.add_argument("--strings", action="store_const", const=STRINGS, dest="batch",
                       help="compare sequence algorithms on the 16–2048 ms grid")
    group.add_argument("--lineage", action="store_const", const=LINEAGE, dest="batch",
                       help="compare ancestor queries on the 16–2048 ms grid")
    group.add_argument("--queries", action="store_const", const=QUERIES, dest="batch",
                       help="compare history and prefix queries on the 16–2048 ms grid")
    group.add_argument("--routes", action="store_const", const=ROUTES, dest="batch",
                       help="compare independent circuits and departure queries on the 16–2048 ms grid")
    group.add_argument("--records", action="store_const", const=RECORDS, dest="batch",
                       help="compare precomputed and on-demand streaks on the 16–2048 ms grid")
    parser.set_defaults(batch=TRANSFER)


def inline(data):
    """A worker request must reproduce every byte, including embedded NULs."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def enrollment(batch=TRANSFER):
    """Keep both methods adjacent for every compiler, without consulting timings."""
    for panel in batch.panels:
        study = panel.STUDY
        name = study.inputs.name.removesuffix("-inputs.json.gz")
        require(study == batch.studies[name], "unexpected study")
        plan = study.plan()
        for args in panel.SAMPLES:
            key = "/".join(map(str, args))
            sample = plan["samples"][key]
            for c in panel.COMPILERS:
                for method in panel.METHODS:
                    build = f"{c}-{method}"
                    case = f"{build}/{key}"
                    yield dict(problem=name, label=case, case=f"{name}/{case}", method=method,
                               language="RUST2024" if c == "rust" else "CPP20",
                               binary_sha256=plan["builds"][build]["binary"],
                               expected_sha256=sample["stdout"], input_sha256=sample["stdin"],
                               input_bytes=sample["size"])


def fixed_digests(body, deadlines):
    """Hash the native variants of a freshly encoded worker.request packet."""
    # Canonical requests put the executable before the limit and the meter
    # flag last. Escaped text in stdin or the answer cannot contain this key.
    # Share the prefix hash across deadlines without building eight bodies.
    flag = b',"work_measurement":true}'
    field = b'"time_ms":' + str(worker.LIMIT).encode() + b','
    head, match, tail = body.partition(field)
    if not match or field in tail or not tail.endswith(flag):
        native = worker.native_packets(body)
        return [worker.digest(native(ms)) for ms in deadlines]
    prefix = sha256(head)
    prefix.update(b'"time_ms":')
    suffix = b',' + tail[:-len(flag)] + b'}'
    result = []
    for ms in deadlines:
        variant = prefix.copy()
        variant.update(str(ms).encode())
        variant.update(suffix)
        result.append(variant.hexdigest())
    return result


def generate(path, batch=TRANSFER):
    """Pin the unmodified packet and all eight native CPU-limit variants."""
    rows = []
    plans = list(enrollment(batch))
    with gzip.open(path, "xb", compresslevel=1) as packets:
        for panel in batch.panels:
            name = panel.STUDY.inputs.name.removesuffix("-inputs.json.gz")
            with TemporaryDirectory() as tmp:
                plan, cases = panel.prepare(Path(tmp))
                require(model.fingerprint(plan) == panel.STUDY.registration, "different native inputs")
                encoded = {key: base64.b64encode((Path(tmp) / key).read_bytes()).decode("ascii")
                           for key in plan["builds"]}
                for spec in plans:
                    if spec["problem"] != name:
                        continue
                    case = cases[spec["label"]]
                    text = inline(case.stdin)
                    if text is None:
                        rows.append(dict(spec, packet=None, fixed=[]))
                        continue
                    p = subprocess.run([case.binary], input=case.stdin, capture_output=True,
                                       check=True, timeout=20)
                    require(not p.stderr and worker.digest(p.stdout) == spec["expected_sha256"],
                            "different worker answer")
                    info = dict(language=spec["language"], stdin=text, expected_stdout=p.stdout.decode("ascii"))
                    body = worker.request(info, encoded[case.binary.name], True, worker.LIMIT,
                                          output_bytes=max(4096, len(p.stdout)))
                    rows.append(dict(spec, packet=worker.digest(body),
                                     fixed=fixed_digests(body, batch.deadlines)))
                    packets.write(body + b"\n")
    return rows


def registered(batch=TRANSFER):
    rows = revision.read(model.HERE / f"{batch.prefix}-requests.json.gz")
    require(model.fingerprint(rows) == batch.registration, "different trial request registration")
    eligible = []
    for spec, row in zip(enrollment(batch), rows, strict=True):
        require(model.exact_object({k: row[k] for k in spec}, spec)
                and set(row) == set(spec) | {"packet", "fixed"}, "unexpected trial packet")
        if row["packet"] is None:
            require(row["fixed"] == [], "unexpected excluded case")
            continue
        require(worker.valid_digest(row["packet"]) and len(row["fixed"]) == len(batch.deadlines)
                and all(map(worker.valid_digest, row["fixed"])), "invalid trial request")
        eligible.append(row)
    require(len(eligible) % 2 == 0 and len({r["packet"] for r in eligible}) == len(eligible),
            "missing or duplicate trial packet")
    for a, b in zip(eligible[::2], eligible[1::2], strict=True):
        require(a["input_sha256"] == b["input_sha256"] and a["method"] != b["method"]
                and a["problem"] == b["problem"] and a["language"] == b["language"]
                and a["label"].split("-", 1)[0] == b["label"].split("-", 1)[0],
                "incomplete compiler pair")
    return eligible


def check(path, specs):
    with gzip.open(path, "rb") as packets:
        for spec, line in zip(specs, packets, strict=True):
            require(line.endswith(b"\n") and worker.digest(line[:-1]) == spec["packet"],
                    "different trial packet or order")


def validate(data, cpu, specs, *, deadlines=limits.LIMITS):
    require(cpu in trial.CPUS and data["meta"]["cpu"] == cpu, "unexpected voting CPU")
    digest = model.fingerprint([s for r in specs for s in r["fixed"]])
    return limits.validate_trials(data, specs, digest, deadlines=deadlines,
                                  expected_kernel=WORKER_KERNELS.get(model.fingerprint(specs)))


def vote_cells(captures, specs, *, deadlines=limits.LIMITS):
    captures = tuple(captures)
    for data, cpu in zip(captures, trial.CPUS, strict=True):
        validate(data, cpu, specs, deadlines=deadlines)
    return collect_votes(captures)


def collect_votes(captures):
    """Group already validated fixed-limit receipts, excluding reused responses."""
    cells = defaultdict(lambda: defaultdict(list))
    seen = set()
    for data, cpu in zip(captures, trial.CPUS, strict=True):
        for group in data["rows"]:
            for row in group["trials"]:
                receipt = row["receipt"]
                digest = receipt["sse_sha256"]
                require(digest not in seen, "reused trial vote")
                seen.add(digest)
                cells[row["index"], row["limit_ms"]][f"cpu{cpu}"].append(receipt["result"]["status"])
    return cells


def predictions(specs, cells, panels, arm, *, deadlines=limits.LIMITS):
    """Use each first trial as-is. Neither later votes nor the other core can replace it."""
    schedules = dict(forward=[], reverse=[])
    for s in specs:
        timings = panels[s["problem"]]["arms"][arm]["timings"]
        for direction, row in zip(schedules, timings[s["label"]], strict=True):
            require(row["case"] == s["label"] and row["spec"]["problem"] == s["problem"]
                    and len(row["estimates"]) == 2, "different measured trial")
            schedules[direction].append(row)
    joined = {}
    for (i, ms), cell in cells.items():
        outcomes = [votes.TLE if ns > ms * 1_000_000 else votes.AC
                    for schedule in schedules.values() for ns in schedule[i]["estimates"]]
        joined[i, ms] = dict(cell, predictions=outcomes)
    result = votes.compare(list(joined.values()), passes=2)
    result["boundaries"] = votes.boundaries(joined, passes=2, deadlines=deadlines)
    result["winner_cases"] = votes.holdout_pairs(specs, joined, schedules, deadlines=deadlines)
    result["winners"] = votes.single_winners(result["winner_cases"])
    result["by_limit"] = {str(ms): votes.compare([v for (_, m), v in joined.items() if m == ms], passes=2)
                          for ms in deadlines}
    result["by_problem"] = {k: votes.compare([v for (i, _), v in joined.items() if specs[i]["problem"] == k],
                                             passes=2)
                            for k in sorted({s["problem"] for s in specs})}
    return result


def read(cpu, batch=TRANSFER):
    data = revision.read(model.HERE / f"{batch.prefix}-limits-cpu{cpu}.json.gz")
    require(cpu in batch.pins and model.fingerprint(data) == batch.pins[cpu], "different native trial votes")
    return data


def registered_score(batch=TRANSFER):
    specs = registered(batch)
    cells = vote_cells([read(cpu, batch) for cpu in trial.CPUS], specs, deadlines=batch.deadlines)
    measured = replay.transfer_score(batch.studies)
    return dict(authority="diagnostic_only", candidate=measured["candidate"],
                inputs=len(specs), launches=len(cells) * 6,
                **{arm: predictions(specs, cells, measured["panels"], arm, deadlines=batch.deadlines)
                   for arm in ("base", "plus")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", type=Path, help="rebuild the pinned request file")
    action.add_argument("--check", type=Path)
    action.add_argument("--pack", type=Path)
    parser.add_argument("--cpu", type=int, choices=trial.CPUS)
    parser.add_argument("--requests", type=Path)
    parser.add_argument("--archive", type=Path)
    add_batches(parser)
    args = parser.parse_args()
    batch = args.batch
    if args.pack:
        if not args.requests or not args.archive or args.cpu is None or args.archive.exists():
            parser.error("use --cpu, --requests and an unused --archive with --pack")
        specs = registered(batch)
        check(args.requests, specs)
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
        counts = validate(data, args.cpu, specs, deadlines=batch.deadlines)
        revision.write(args.archive, data)
        print(json.dumps(dict(sha256=model.fingerprint(data), cells=len(counts),
                              unanimous=sum(len(c) == 1 for c in counts.values()))))
    elif args.requests or args.archive or args.cpu is not None and not args.check:
        parser.error("unexpected capture arguments")
    elif args.check:
        check(args.check, registered(batch))
    elif args.prepare:
        data = generate(args.prepare, batch)
        require(model.fingerprint(data) == batch.registration, "different trial inputs")
    else:
        print(json.dumps(registered_score(batch), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
