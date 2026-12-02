"""Freeze one common clock, four runtimes and two held-out contest problems."""
import argparse
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from statistics import median
import subprocess
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
CONTEST_COMMIT = "27da16c9dd540d54f72bb2fd8344a569110a4a5b"
STANDARD_COMMIT = "f64dbb899f90eab07fa1cd0922a95020b02d63be"
STANDARD_DIR = "docs/durante/cloud-run-standard-clock"
STANDARD_PAYLOAD = "39cb9a4969e71f5d783ba4b5e05b71c02d8b65d5f5b36c6f6dd9048e4e4a38ef"
REFERENCE_JOURNAL = "c86e1af64c71ed3408b5fa3c52ecddddd8dd088301301aab3e6bdeec00daae8f"
PROBLEMS = ("kmp", "lcs")
SOURCES = {"jvm": "Main.java", "beam": "sol.erl", "pypy": "sol.py", "js": "sol.js"}
CLOUD = tuple(f"h{i}" for i in range(5))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def git_file(repo, commit, path):
    return subprocess.check_output(["git", "-C", repo, "show", f"{commit}:{path}"])


def contest_files(repo, build, javac, erl, *, problem_names=PROBLEMS):
    fixtures = build / "problems.py"
    fixtures.write_bytes(git_file(repo, CONTEST_COMMIT, "tests/contest/problems.py"))
    spec = importlib.util.spec_from_file_location("contest_problems", fixtures)
    problems = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(problems)
    files = {}
    targets = []
    for problem in problem_names:
        work = build / problem
        binary_dir = work / "bin"
        binary_dir.mkdir(parents=True)
        data = problems.generate(problem, "lite")
        answer = problems.reference(problem, data).encode()
        files[f"{problem}/input"] = data
        files[f"{problem}/expected"] = answer
        for language, original in SOURCES.items():
            raw = git_file(repo, CONTEST_COMMIT, f"tests/contest/{problem}/{original}")
            name = {"pypy": "solve.py", "js": "solve.js"}.get(language, original)
            source = f"{problem}/src/{name}"
            files[source] = raw
            (work / name).write_bytes(raw)
            if language == "jvm":
                subprocess.run([javac, "--release", "17", "-g:none", "-d", binary_dir, work / name], check=True)
                binaries = sorted(binary_dir.glob("*.class"))
                if {b.name for b in binaries} != {"Main.class", "Main$Reader.class"}:
                    raise ValueError(f"unexpected Java files for {problem}")
                for binary in binaries:
                    files[f"{problem}/bin/{binary.name}"] = binary.read_bytes()
                program = f"{problem}/bin/Main.class"
            elif language == "beam":
                expr = ('[Dir] = init:get_plain_arguments(), '
                        'case compile:file("sol.erl", [deterministic,no_debug_info,report,{outdir,Dir}]) of '
                        '{ok,sol} -> halt(0); _ -> halt(1) end.')
                subprocess.run([erl, "+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell",
                                "-eval", expr, "-extra", binary_dir], cwd=work, check=True)
                program = f"{problem}/bin/sol.beam"
                files[program] = (binary_dir / "sol.beam").read_bytes()
            else:
                program = source
            targets.append(dict(case=f"{language}-contest-{problem}", problem=problem, runtime=language,
                                source=source, program=program, input=f"{problem}/input",
                                expected=f"{problem}/expected", source_sha256=digest(raw),
                                program_sha256=digest(files[program]), input_sha256=digest(data),
                                stdout_sha256=digest(answer)))
    files["manifest.json"] = encoded(dict(files={k: digest(v) for k, v in files.items()}, targets=targets))
    return files, targets


def schedule(keys, group, reps, mode):
    return [[key, repeat, mode] for repeat in range(reps) for key in
            sorted(keys, key=lambda k: digest(f"anonymous-pages-v1/{group}/{repeat}/{k}".encode()))]


def reference_medians(aonohako, controls):
    raw = git_file(aonohako, STANDARD_COMMIT, f"{STANDARD_DIR}/evidence/gce/trials.jsonl.gz")
    if digest(raw) != REFERENCE_JOURNAL:
        raise ValueError("different historical pinned GCE observations")
    rows = [json.loads(line) for line in gzip.decompress(raw).splitlines()]
    medians = {}
    for key in controls:
        runs = [r for r in rows if r["case"] == key and r["policy"] == "off"]
        if (sorted(r["rep"] for r in runs) != list(range(7))
                or any(r["returncode"] or r["affinity"] != [1] or r["effective_thp_disable"] != 1 for r in runs)):
            raise ValueError(f"invalid historical calibration for {key}")
        medians[key] = median(r["cpu_ns"] for r in runs)
    return medians


def add(archive, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


def build(args):
    if digest(args.previous.read_bytes()) != STANDARD_PAYLOAD:
        raise ValueError("previous payload does not match the frozen Aonohako trial")
    prior_raw = git_file(args.aonohako, STANDARD_COMMIT, f"{STANDARD_DIR}/registration.json")
    prior = json.loads(prior_raw)
    if prior["payload_sha256"] != STANDARD_PAYLOAD:
        raise ValueError("different parent registration")
    with tempfile.TemporaryDirectory() as temp:
        files, unseen = contest_files(args.durante, Path(temp), args.javac, args.erl)
    targets = prior["targets"] + unseen
    keys = [t["case"] for t in targets]
    controls = prior["controls"]
    if len(set(keys)) != 24 or len(set(controls)) != 24 or set(keys) & set(controls):
        raise ValueError("wrong target or control set")
    orders = {h: schedule(controls, h, 3, "off") + schedule(keys, h, 3, "off") for h in CLOUD}
    orders["gce"] = schedule(keys, "gce", 7, "default")
    trial = encoded(dict(orders=orders, standard_payload_sha256=STANDARD_PAYLOAD))
    guest = (HERE / "guest.py").read_bytes()
    with tarfile.open(args.previous) as old, args.output.open("xb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as new:
            for member in old:
                if member.name == "trial.json":
                    continue
                stream = old.extractfile(member)
                if member.name == "guest.py":
                    member.name = "standard_guest.py"
                new.addfile(member, stream)
            for name, data in sorted(files.items()):
                add(new, "contest/" + name, data)
            add(new, "guest.py", guest)
            add(new, "trial.json", trial)
    cal = json.loads((HERE.parent / "resident_pages/results.json").read_bytes())["calibration"]
    price = cal["median_ns_per_avoided_fault"]
    if price != [13852773, 9344]:
        raise ValueError("the independent Milan first-touch price changed")
    reg = dict(prior, parent_commit=STANDARD_COMMIT, parent_registration_sha256=digest(prior_raw),
               standard_payload_sha256=STANDARD_PAYLOAD, contest_commit=CONTEST_COMMIT, contest_tier="lite",
               contest_manifest_sha256=digest(files["manifest.json"]), standard_guest_sha256=prior["guest_sha256"],
               guest_sha256=digest(guest), trial_sha256=digest(trial), orders=orders, targets=targets,
               previous_targets=[r["case"] for r in prior["targets"]], unseen_targets=[r["case"] for r in unseen],
               payload_sha256=digest(args.output.read_bytes()), reference_controls=reference_medians(args.aonohako, controls),
               boot_reference_journal_sha256=REFERENCE_JOURNAL, reference_controls_journal_sha256=REFERENCE_JOURNAL,
               page_price_ns=price, page_kib=4, cloud_region="asia-northeast3", replacement_workers=0,
               acceptance="All 24 estimates within 30% inclusive of the new ordinary pinned GCE medians; "
                          "missing samples or incomplete runs cannot pass.",
               model="Use one common worker scale from the 24 frozen standardized reference control medians. "
                     "Charge scale*cpu-min(scale*system,price*min(minor_faults,sampled_anon_rss_peak_kib/4)). "
                     "Take each worker median and the second-smallest of the five. Compare baseline and total RSS, "
                     "report all 16 regression and 8 previously unseen target estimates.")
    args.registration.write_bytes(encoded(reg))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("durante", "aonohako", "previous", "output", "registration"):
        cli.add_argument("--" + option, type=Path, required=True)
    cli.add_argument("--javac", default="javac")
    cli.add_argument("--erl", default="erl")
    build(cli.parse_args())
