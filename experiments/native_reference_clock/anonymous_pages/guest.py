"""Measure anonymous leader RSS for submissions while retaining the frozen native clock."""
import argparse
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time


SAMPLE_INTERVAL_NS = 1_000_000
WALL_LIMIT_NS = 60_000_000_000
PROBLEMS = ("kmp", "lcs")
SOURCES = {"jvm": "Main.java", "beam": "sol.erl", "pypy": "solve.py", "js": "solve.js"}


def anon_kib(statm, page_kib):
    fields = statm.split()
    if len(fields) < 3:
        return None
    try:
        virtual, resident, shared = map(int, fields[:3])
    except ValueError:
        return None
    if virtual <= 0 or not 0 <= shared <= resident:
        return None
    return (resident - shared) * page_kib


def wait_sampled(child, deadline):
    """Sample the executed leader only and reap it exactly once."""
    proc = Path(f"/proc/{child.pid}")
    statm = proc / "statm"
    cmdline = proc / "cmdline"
    try:
        observer_argv = Path("/proc/self/cmdline").read_bytes()
    except OSError:
        observer_argv = b""
    executed = False
    page_kib = os.sysconf("SC_PAGE_SIZE") // 1024
    previous = time.monotonic_ns()
    next_tick = previous
    count = 0
    peak = None
    max_gap = 0
    while True:
        pid, status, usage = os.wait4(child.pid, os.WNOHANG)
        now = time.monotonic_ns()
        if pid:
            child.returncode = os.waitstatus_to_exitcode(status)
            return usage, dict(sampled_anon_rss_peak_kib=peak, sample_count=count,
                               sample_interval_ns=SAMPLE_INTERVAL_NS,
                               sample_max_gap_ns=max(max_gap, now - previous) if count else None)
        if now >= deadline:
            raise TimeoutError("native submission exceeded its wall watchdog")
        try:
            # Popen can return before procfs stops reporting the observer's
            # inherited address space. All enrolled argv differ from ours.
            if not executed:
                argv = cmdline.read_bytes()
                executed = bool(argv and observer_argv and argv != observer_argv)
            observed = anon_kib(statm.read_bytes(), page_kib) if executed else None
        except OSError:
            # A reaped/exiting or unreadable process has no valid statm sample.
            observed = None
        if observed is not None:
            now = time.monotonic_ns()
            peak = observed if peak is None else max(peak, observed)
            max_gap = max(max_gap, now - previous)
            previous = now
            count += 1
        next_tick = max(next_tick + SAMPLE_INTERVAL_NS, now)
        delay = min(deadline, next_tick) - time.monotonic_ns()
        if delay > 0:
            time.sleep(delay / 1_000_000_000)


def measure(argv, data, cwd, expected):
    with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        inp.write(data)
        inp.seek(0)
        start = time.monotonic_ns()
        child = subprocess.Popen(argv, cwd=cwd, stdin=inp, stdout=out, stderr=err, start_new_session=True)
        try:
            usage, samples = wait_sampled(child, start + WALL_LIMIT_NS)
        except BaseException:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)
            raise
        elapsed = time.monotonic_ns() - start
        out.seek(0)
        digest = sha256()
        for block in iter(lambda: out.read(65536), b""):
            digest.update(block)
        observed = digest.hexdigest()
        if child.returncode or err.tell() or observed != expected:
            raise RuntimeError(f"incorrect submission exit, stderr or output (exit {child.returncode}, sha256 {observed})")
    user = round(usage.ru_utime * 1_000_000) * 1000
    system = round(usage.ru_stime * 1_000_000) * 1000
    return dict(**samples, returncode=child.returncode, stdout_sha256=observed,
                user_ns=user, system_ns=system, cpu_ns=user + system, elapsed_ns=elapsed,
                minor_faults=usage.ru_minflt, major_faults=usage.ru_majflt, peak_rss_kib=usage.ru_maxrss)


def add_contest(panel, folder):
    from managed_guest import runtime_commands
    from native_guest import checked_path, file_sha

    manifest = json.loads((folder / "manifest.json").read_bytes())
    files = manifest["files"]
    for path, expected in files.items():
        if file_sha(checked_path(folder, path)) != expected:
            raise ValueError(f"changed contest artifact {path}")
    rows = {row["case"]: row for row in manifest["targets"]}
    names = {f"{lang}-contest-{problem}" for lang in SOURCES for problem in PROBLEMS}
    if set(rows) != names or len(rows) != len(manifest["targets"]):
        raise ValueError("unexpected or duplicate contest submission")
    for problem in PROBLEMS:
        commands = runtime_commands(folder / problem)
        data = (folder / problem / "input").read_bytes()
        for lang, filename in SOURCES.items():
            key = f"{lang}-contest-{problem}"
            row = rows[key]
            argv, _, exe, program = commands[lang]
            if lang == "beam":
                argv = [("sol" if arg == "vm_suite" else arg) for arg in argv]
                program = "bin/sol.beam"
            paths = {"program": f"{problem}/{program}", "input": f"{problem}/input", "expected": f"{problem}/expected"}
            exe_sha = panel.identity["runtime_sha256"][lang]
            if (row["runtime"] != lang or key in panel.targets or file_sha(exe) != exe_sha
                    or any(row[field] != path for field, path in paths.items())
                    or files[paths["program"]] != row["program_sha256"]
                    or files[paths["input"]] != row["input_sha256"]
                    or files[paths["expected"]] != row["stdout_sha256"]
                    or files[f"{problem}/src/{filename}"] != row["source_sha256"]):
                raise ValueError(f"contest enrollment mismatch for {key}")
            for policy in ("default", "off"):
                panel.cases[f"{policy}/{key}"] = argv, data, row, exe_sha
            panel.targets.append(key)
    panel.identity["contest_manifest_sha256"] = file_sha(folder / "manifest.json")


def build_panel(root):
    # These immutable modules are included verbatim in the study payload.
    from native_guest import file_sha
    from page_guest import set_policy
    from standard_guest import StandardPanel, nursery_policy

    class AnonymousPanel(StandardPanel):
        def run(self, key, rep):
            policy, name = key.split("/", 1)
            if name not in self.targets:
                return super().run(key, rep)
            if not self.identity["policy_supported"]:
                raise RuntimeError(self.identity["policy_error"])
            argv, data, case, executable = self.cases[key]
            inherited = self.identity["inherited_thp_disable"]
            with nursery_policy(policy):
                try:
                    effective = set_policy(1 if policy == "off" else inherited)
                    metrics = measure(argv, data, self.root, case["stdout_sha256"])
                finally:
                    set_policy(inherited)
            self.ordinal += 1
            row = dict(**self.identity, **metrics, case=name, request_key=key, rep=rep, policy=policy,
                       effective_thp_disable=effective, ordinal=self.ordinal, program_sha256=case["program_sha256"],
                       executable_sha256=executable, input_sha256=case["input_sha256"])
            if "source_sha256" in case:
                row["source_sha256"] = case["source_sha256"]
            return row

    root = root.resolve()
    panel = AnonymousPanel(root)
    page_bytes = os.sysconf("SC_PAGE_SIZE")
    if page_bytes != 4096:
        raise ValueError(f"registered reference requires 4096-byte pages, observed {page_bytes}")
    panel.identity["page_size_kib"] = page_bytes // 1024
    add_contest(panel, root / "contest")
    panel.identity["standard_guest_sha256"] = file_sha(root / "standard_guest.py")
    return panel


def main():
    from native_guest import Handler, timed_out

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--batch", choices=["gce"])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    panel = build_panel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    if args.batch:
        if args.out is None or panel.identity["available_affinity"] != [1]:
            raise ValueError("reference process must start pinned to CPU 1")
        args.out.mkdir(exist_ok=True, parents=True)
        with (args.out / "identity.json").open("x") as stream:
            json.dump(panel.identity, stream, sort_keys=True)
        with (args.out / "trials.jsonl").open("x") as stream:
            if panel.identity["policy_supported"]:
                for case, rep, mode in panel.trial["orders"]["gce"]:
                    print(json.dumps(panel.run(f"{mode}/{case}", rep), sort_keys=True), file=stream, flush=True)
    else:
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
            server.panel = panel
            server.serve_forever()


if __name__ == "__main__":
    main()
