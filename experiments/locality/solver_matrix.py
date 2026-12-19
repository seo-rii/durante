"""Cross two algorithms and two language toolchains on identical inputs.

Each task uses one new xorshift32 seed at every size. The compiler,
generator, native schedule and work prices match the earlier paired study.
"""
from . import crossover_replay as crossover, default_model as model, long_worker as worker
from . import solver_pairs as pairs, worker_inputs
from collect import require


CAPTURES = (
    ("CPU 1", model.HERE / "solver-matrix-replay.json.gz", 1,
     "39fdfdd6873334542ebe276f52f74a099d5692b5c3ffc10291961704e2d6f0c8"),
    ("CPU 3", model.HERE / "solver-matrix-cpu3.json.gz", 3,
     "dcea95ec0707e2cae25682138d2a36f8201c755011a4c963c840a868c098aa0b"),
)
SEEDS = {"merge": 0xb7e15163, "mst": 0x243f6a88, "kmer": 0x85a308d3,
         "subsets": 0x13198a2e, "lis": 0x03707344, "inverse": 0xa4093822}
# A is the algorithm in solver_pairs.cpp, B the one in solver_pairs.rs.
# Every implementation runs once in each position per task. All twelve
# ordered transitions between different binaries also occur once.
PROGRAMS = (("CPP20", "A"), ("CPP20", "B"), ("RUST2024", "A"), ("RUST2024", "B"))
ORDERS = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
COUNT = len(PROGRAMS) * len(SEEDS) * len(ORDERS)
ANSWERS = {
    "merge": [243725842307, 806281578895, 2326556061377, 5888311991352],
    "mst": [4738974978, 11509498139, 23940797829, 44021561800],
    "kmer": [2979, 6327, 11709, 19562],
    "subsets": [213586694499933, 1069814452921304, 5362260971727661, 26832927214964115],
    "lis": [559, 989, 1662, 2559],
    "inverse": [883586445, 668379195, 250777529, 992756065],
}
BINARIES = {
    "guest0": "c0db6ac28c117eb20a394a58b53e4e6dea0463b57f912f457caaf25bb6194507",
    "guest1": "800d84696c4fccbbe38a9870958ed0795c7bd38923b272d271999e2240771d02",
    "guest2": "57a24ca9ca6f20f0b658c69bc44a140ab31ef24574595d6b9ed016d65a6a941f",
    "guest3": "7ea49feebf6f4b6a908a690cb559c4b84357c1162c2596963278904bf173fca2",
}
SOURCES = {
    "guest0": "3cf923b69ec62481ac42feddd6f26042bcccc6262e35e9c7ed50f95837e71b56",
    "guest1": "e4c2f8569c20abd17d94b93876b67fcc55ab3ceb5ff4b1b655e5fa037dc5ab91",
    "guest2": "6dd0eec8095e725be9bcca3209d905143a35309f11b0bca730fb805115840f34",
    "guest3": "fdc5ba9b3bbf7ed612af8f95902bac5fd4e045b974a7fe1b9e8188a9c73e64d6",
}
ORDINARY = "a13180bdc92f096102cd63e867b121c73e8b37c2d8d4b85b1d3ea5e210e3e40f"
NATIVE = "cc8185f0dce71e73bb2ab3b22bc3835a6757f8af6cdcf0cb021a19ef17928d0a"
REGISTRATION = "61583bfab40721090ece699f0d8ff57669f63e6a75a2d166ae88400fa7031329"


def commands():
    result = {}
    for i, (lang, _) in enumerate(PROGRAMS):
        cmd = pairs.COMMANDS[lang]
        if i in (1, 2):
            cmd = (*cmd[:-1], cmd[-1].replace("solver_pairs", "solver_mirror"))
        result[f"guest{i}"] = cmd
    return result


def cases():
    for level in range(len(ORDERS)):
        for j, (task, sizes) in enumerate(pairs.SIZES.items()):
            text = pairs.stdin(task, sizes[level], SEEDS[task])
            for program in ORDERS[(j + level) % len(ORDERS)]:
                yield task, level, program, text


def registration():
    for key, cmd in commands().items():
        require(worker.digest((model.HERE / cmd[-1]).read_bytes()) == SOURCES[key], "different solver source")
    for task, level, i, text in cases():
        lang, algorithm = PROGRAMS[i]
        n = pairs.SIZES[task][level]
        output = f"{ANSWERS[task][level]}\n".encode()
        spec = dict(case=f"{task}/{n}/{lang}/{algorithm}", problem=task, level=level, language=lang,
                    algorithm=algorithm, binary_sha256=BINARIES[f"guest{i}"], input_sha256=worker.digest(text),
                    expected_sha256=worker.digest(output))
        yield spec, text, output


def prepare(path):
    registered = list(registration())
    binaries, answers = pairs.build(commands(), SEEDS)
    require(answers == ANSWERS, "different full solver answers")
    require({k: worker.digest(b) for k, b in binaries.items()} == BINARIES, "different solver binaries")
    elfs = {BINARIES[key]: data for key, data in binaries.items()}
    packets = ((spec, elfs[spec["binary_sha256"]], text, output) for spec, text, output in registered)
    require(worker_inputs.write_requests(path, packets) == ORDINARY, "different solver requests")


def contrasts(groups):
    tasks = [(task, level) for task in SEEDS for level in range(len(ORDERS))]
    # In either column vary exactly one design factor on an identical
    # input. Libraries and code generation may still affect both columns.
    algorithms = pairs.relative((groups[task, i, lang, "A"], groups[task, i, lang, "B"])
                                for task, i in tasks for lang in pairs.COMMANDS)
    toolchains = pairs.relative((groups[task, i, "CPP20", option], groups[task, i, "RUST2024", option])
                                for task, i in tasks for option in ("A", "B"))
    growth = pairs.relative((groups[task, i - 1, lang, option], groups[task, i, lang, option])
                            for task, i in tasks if i for lang, option in PROGRAMS)
    return dict(algorithms=algorithms, toolchains=toolchains, growth=growth)


def checked_schedule(data):
    specs = [s for s, _, _ in registration()]
    require(model.fingerprint(specs) == REGISTRATION, "different matrix registration")
    rows, result = crossover.checked_rows(data, specs, offset=0, count=COUNT, ordinary=ORDINARY, native=NATIVE)
    groups = {(s["problem"], s["level"], s["language"], s["algorithm"]): row
              for s, row in zip(specs, rows, strict=True)}
    result.update(contrasts(groups))
    result["scale_bounds"] = pairs.scale_bounds(rows)
    return rows, result


def score(data):
    return checked_schedule(data)[1]


def read_capture(path, requests=None):
    pins = {file: sha for _, file, _, sha in CAPTURES}
    return crossover.read_capture(path, pins, requests, offset=0, count=COUNT, expected=ORDINARY)


def registered_scores(requests=None):
    return pairs.score_captures(CAPTURES, read_capture, checked_schedule, requests,
                                ("algorithms", "toolchains", "growth"))


if __name__ == "__main__":
    pairs.cli(__doc__, count=COUNT, ordinary=ORDINARY, prepare=prepare, read_capture=read_capture,
              score=score, registered_scores=registered_scores)
