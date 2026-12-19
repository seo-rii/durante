"""Replay the native subset of four registered hundred-case Aonohako packets.

Only the Python input generators run here. The eight original Main executables
are read from their shared archive, with no local compiler or guest execution.
"""
import base64
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from . import default_model as model
from .archive_panel import digest, git, verified
from .component_holdout import AONOHAKO, wire
from collect import require


BASE = "component-corpus100"
REGISTRATIONS = {
    BASE: "8416a678038572ffe8b0b487c76ddfb5d8c1bca25e936a991e556a21ddf6d0e1",
    BASE + "-validation": "b5c526b9f1f712bb310b1552971b6b6f1e0e1d29585dfcaa195592bde934191f",
    BASE + "-confirmation": "aacb8bba7286bb21e43b445809b64472820215382e94023325c7b3534ca2e1a4",
    BASE + "-startup": "1ecea7d65f942c831304301d2f686db37a589157b2a7b50c7fadc6c33304b949",
}
NATIVE = {"CPP20": ("dreaming", "plane", "posterize", "scrivener", "wall"),
          "RUST2024": ("convolution", "money", "rice")}
ORIGINAL = "149330a0fec3bd8afee3a39add94a05994ea39f9"
SEEDED = "b8892c64caaf84a918211cf0ba713e6fad6b2a2b"
CORPUS = "experiments/contest_hundred/"
GENERATORS = (
    "tests/contest/problems.py", CORPUS + "corpus.py", CORPUS + "named.py", CORPUS + "additional.py",
    "experiments/contest_accuracy/money.py", "experiments/contest_accuracy/plane.py",
    "experiments/contest_accuracy/rice.py", "experiments/contest_warm/dreaming.py",
    "experiments/contest_warm/posterize.py", "experiments/contest_warm/scrivener.py",
)


def _artifacts(raw, groups):
    """Authenticate every file, including non-native members sharing the archive."""
    wanted = {f"{src}/{name}": sha for src, files in groups.items() for name, sha in files.items()}
    binaries = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        for member in archive:
            require(member.isfile() and member.name in wanted, "unexpected or repeated corpus artifact")
            data = verified(archive.extractfile(member).read(), wanted.pop(member.name))
            src, name = member.name.split("/")
            if name == "Main":
                require(data.startswith(b"\x7fELF\x02\x01\x01") and data[18:20] == b"\x3e\x00",
                        "wrong corpus ELF format")
                binaries[src] = data
    require(not wanted, "missing corpus artifact")
    return binaries


def _recover(sources):
    def read(panel, name):
        return git(sources, f"docs/durante/{panel}/{name}", AONOHAKO)

    panels, groups, inputs, programs = [], {}, set(), {}
    required = {(lang, problem, i) for lang, problems in NATIVE.items() for problem in problems for i in range(1, 6)}
    for panel, sha in REGISTRATIONS.items():
        reg = model.decode_report(verified(read(panel, "registration.json"), sha))
        requests = verified(read(panel, "request-manifest.json"), reg["request_manifest_sha256"])
        cases = model.decode_report(requests)["cases"]
        require(reg["corpus_commit"] == (ORIGINAL if panel == BASE else SEEDED)
                and len(cases) == len(set(reg["case_order"])) == 100
                and [r["case_id"] for r in cases] == reg["case_order"], "wrong corpus or request order")
        native = [r for r in cases if r["language"] in NATIVE]
        require(len(native) == len(required) and {(r["language"], r["problem"], r["variant"])
                                                 for r in native} == required, "wrong native subset")
        for r in cases:
            src, files = r["source_sha256"], r["artifact_digests"]
            require(groups.setdefault(src, files) == files and r["input_sha256"] not in inputs,
                    "changed artifacts or repeated corpus input")
            inputs.add(r["input_sha256"])
            if r["language"] in NATIVE:
                require(r["entry_point"] == "Main" and files.keys() == {"Main"}
                        and programs.setdefault(r["problem"], src) == src, "wrong native executable")
        panels.append((panel, reg, cases))

    first = panels[0][1]
    verified(read(BASE, "packet.py"), first["source_sha256"]["packet.py"])
    archive = verified(read(BASE, "artifacts.tar.gz"), first["artifacts_archive_sha256"])
    require(all(reg["artifacts_archive_sha256"] == first["artifacts_archive_sha256"] for _, reg, _ in panels),
            "different artifact archive")
    binaries = _artifacts(archive, groups)
    require(len(groups) == 20 and set(programs.values()) == binaries.keys()
            and len(set(map(digest, binaries.values()))) == 8, "wrong corpus programs")
    return panels, binaries


def manifests(sources: Path):
    """Return all 100 requests per panel in their original order for receipt checks."""
    return _recover(sources)[0]


def _stage(root, commit, original_sha):
    """Stage just the two pinned generators' dependencies, even in sparse checkouts."""
    def read(name):
        return git(model.HERE.parents[1], name, commit)

    def put(name, raw):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    original = verified(read(CORPUS + "manifest.json"), original_sha)
    put(CORPUS + "manifest.json", original)
    if commit == SEEDED:
        put(CORPUS + "validation-v2.json", read(CORPUS + "validation-v2.json"))
    for name in GENERATORS:
        put(name, read(name))
    sources = {r["source_repo_path"]: r["source_sha256"] for r in model.decode_report(original)["cases"]}
    for name, sha in sources.items():
        put(name, verified(read(name), sha))


def _generate(panels):
    """Recheck all four original corpus manifests, retaining only native I/O."""
    material = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for panel, reg, cases in panels:
            tree = root / reg["corpus_commit"]
            if not tree.exists():
                _stage(tree, reg["corpus_commit"], panels[0][1]["corpus_manifest_sha256"])
            # Isolate both versions of named.py and their import paths from the collector.
            with tempfile.TemporaryDirectory(dir=root) as scratch:
                dest = Path(scratch) / "export"
                cmd = [sys.executable, "-E", "-S", "-B", tree / CORPUS / "corpus.py", "--export", dest]
                if "input_namespace" in reg:
                    cmd += ["--seed-namespace", reg["input_namespace"]]
                subprocess.run(cmd, cwd=tree, check=True, stdout=subprocess.DEVNULL)
                raw = verified((dest / "manifest.json").read_bytes(), reg["corpus_manifest_sha256"])
                index = {r["case_id"]: r for r in model.decode_report(raw)["cases"]}
                for case in cases:
                    spec = index[case["case_id"]]
                    require(all(spec[k] == case[k] for k in ("language", "problem", "variant", "source_sha256"))
                            and spec["stdin_sha256"] == case["input_sha256"]
                            and spec["stdout_sha256"] == case["expected_sha256"], "wrong generated corpus")
                    if case["language"] in NATIVE:
                        material[panel + "/" + case["case_id"]] = (
                            verified((dest / spec["stdin"]).read_bytes(), case["input_sha256"]),
                            verified((dest / spec["stdout"]).read_bytes(), case["expected_sha256"]))
    return material


def _request(reg, case, binary, stdin, stdout):
    # packet.py hashes compact JSON in insertion order with the raw watchdog.
    # accepted_limit_ms is a separate qualification threshold.
    body = dict(lang=case["language"], problem_id="component-live-" + case["case_id"], entry_point="Main",
                stdin=stdin.decode(), binaries=[dict(name="Main", data_b64=base64.b64encode(binary).decode())],
                emit_logs=True, capture_limits=dict(stdout_bytes=reg["stdout_capture_bytes"]),
                expected_stdout=stdout.decode(), limits=dict(time_ms=reg["raw_watchdog_ms"],
                memory_mb=reg["memory_mb"], wall_time_ms=reg["wall_time_ms"], output_bytes=reg["stdout_execution_bytes"]))
    verified(wire(body), case["request_sha256"])


def inputs(rows, args, *, with_oracle=False):
    panels, binaries = _recover(args.sources)
    index = {panel + "/" + r["case_id"]: (panel, reg, r)
             for panel, reg, cases in panels for r in cases if r["language"] in NATIVE}
    require(len(rows) == len(index) and {r["case"] for r in rows} == index.keys(), "wrong corpus selection")
    fields = ("problem", "language", "variant", "source_sha256", "input_sha256", "expected_sha256", "request_sha256")
    for row in rows:
        panel, reg, case = index[row["case"]]
        expected = dict(panel=panel, binary_sha256=case["artifact_digests"]["Main"], **{k: case[k] for k in fields})
        require(model.exact_object({k: row.get(k) for k in expected}, expected), "changed corpus identity")

    material = _generate(panels)
    for row in rows:
        _, reg, case = index[row["case"]]
        binary = binaries[case["source_sha256"]]
        stdin, stdout = material[row["case"]]
        _request(reg, case, binary, stdin, stdout)
        yield (row, binary, stdin, stdout) if with_oracle else (row, binary, stdin)
