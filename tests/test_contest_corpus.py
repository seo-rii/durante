import contextlib
import hashlib
import io
import json
import os
import random
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import contest_corpus as corpus


def budget_row(mode, requested, reported, instructions):
    half = mode == "budget-half"
    return {
        "errors": [], "warnings": [], "harness_killed": False,
        "output_ok": True, "stderr": "", "exit": 123 if half else 0, "budget": requested,
        "report": {
            "execution": {"cleanup_complete": True, "records_cleanup_complete": True,
                          "state": "work_budget_exceeded" if half else "complete", "exit_code": 0},
            "measurement": {"complete": not half, "valid": not half,
                            "instructions": None if half else instructions,
                            "rep_breakdown": {"movs_bytes": 0, "stos_bytes": 0}},
            "work_budget": {"limit": reported, "instructions": instructions, "movs_bytes": 0, "stos_bytes": 0,
                            "status": "exceeded" if half else "within_budget",
                            "observation": "live" if half else "terminal"},
        },
    }


class ContestCorpusTest(unittest.TestCase):
    def test_dijkstra_heap_strictly_decreases_every_sink(self):
        for seed in range(5):
            data = corpus.problems.gen_dijkstra_heap(random.Random(seed), pivots=4, sinks=9)
            rows = data.splitlines()
            n, edges = map(int, rows[0].split())
            self.assertEqual((n, edges), (14, 40))
            self.assertEqual(len(rows) - 1, edges)
            choices = {v: [] for v in range(6, n + 1)}
            links = set()
            for row in rows[1:]:
                u, v, w = map(int, row.split())
                if v in choices:
                    choices[v].append((u, u - 1 + w))
                else:
                    links.add((u, v, w))
            self.assertEqual(links, {(i, i + 1, 1) for i in range(1, 5)})
            for sink in choices.values():
                ordered = sorted(sink)
                self.assertEqual([u for u, _ in ordered], [2, 3, 4, 5])
                costs = [d for _, d in ordered]
                self.assertEqual(costs, list(range(costs[0], costs[0] - 4, -1)))
                self.assertGreater(costs[-1], 4)
            self.assertEqual(corpus.problems.reference("dijkstra_heap", data), corpus.problems.ref_dijkstra(data))

    def test_dijkstra_heap_uses_existing_submission_in_the_native_driver(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "results"
            with contextlib.redirect_stdout(io.StringIO()):
                result = corpus.main(["--native-only", "--lang", "python", "--problem", "dijkstra_heap",
                                      "--tier", "lite", "--cpus", str(min(os.sched_getaffinity(0))),
                                      "--output-dir", str(output)])
            self.assertEqual(result, 0)
            row, = json.loads((output / "results.json").read_bytes())["rows"]
            self.assertTrue(row["output_ok"])
            self.assertEqual(row["problem"], "dijkstra_heap")

    @unittest.skipUnless(shutil.which("erl"), "requires Erlang/OTP")
    def test_runtime_locator_round_trips_non_ascii_paths(self):
        installed = corpus.erlang_environment()
        with tempfile.TemporaryDirectory() as temp:
            area = Path(temp)
            root = area / "테스트 OTP"
            root.symlink_to(installed["ROOTDIR"], target_is_directory=True)
            bindir = area / "테스트 bin"
            bindir.symlink_to(installed["BINDIR"], target_is_directory=True)
            (area / "erl").symlink_to(bindir / "erlexec")
            settings = dict(installed, ROOTDIR=str(root), BINDIR=str(bindir))
            with patch.dict(os.environ, settings | {"PATH": str(area) + os.pathsep + os.environ["PATH"]}):
                self.assertEqual(corpus.erlang_environment(), settings)

    @unittest.skipUnless(shutil.which("erl") and shutil.which("erlc"), "requires Erlang/OTP")
    def test_erlang_cell_runs_the_installed_native_launcher(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "input"
            path.write_bytes(b"aaaaa\naaa\n")
            inputs = {("kmp", "lite"): (path, b"3 6\n", "test-digest")}
            out = root / "results"
            with patch.object(corpus, "prepare_inputs", return_value=inputs), contextlib.redirect_stdout(io.StringIO()):
                status = corpus.main(["--native-only", "--lang", "erlang", "--problem", "kmp",
                                      "--cpus", str(min(os.sched_getaffinity(0))), "--output-dir", str(out)])
            self.assertEqual(status, 0)
            row, = json.loads((out / "results.json").read_bytes())["rows"]
            launcher = Path(row["command"][0])
            self.assertEqual(launcher.name, "erlexec")
            with launcher.open("rb") as f:
                self.assertEqual(f.read(4), b"\x7fELF")
            self.assertTrue(row["output_ok"])

    @unittest.skipUnless(shutil.which("erl") and shutil.which("erlc"), "requires Erlang/OTP")
    def test_erlang_submissions_solve_independent_oracles_on_piped_input(self):
        cases = {
            "bfs_grid": b"3 4\n....\n###.\n..#.\n",
            "dijkstra": b"5 5\n1 2 9\n1 3 1\n3 2 2\n2 4 5\n3 4 10\n",
            "lcs": b"banana\nananas\n",
            "fenwick": b"4 4\n1000000000 1000000000 1000000000 0\n2 1 4\n1 4 7\n2 4 4\n2 2 4\n",
            "kmp": b"aaaaa\naaa\n",
            "sort_bs": b"5 5\n3 -5 3 4 -5\n-6 -5 1 3 4\n",
            "deep_dfs": b"5\n4 5\n3 1\n2 5\n3 4\n",
        }
        self.assertEqual(set(cases), set(corpus.problems.PROBLEMS))
        with tempfile.TemporaryDirectory() as temp:
            for problem, data in cases.items():
                with self.subTest(problem=problem):
                    out = Path(temp) / problem
                    out.mkdir()
                    cmd = corpus.LANGS["erlang"].build(problem, corpus.CONTEST / problem / "sol.erl", out, [])
                    row = subprocess.run(cmd, input=data, capture_output=True, timeout=30)
                    self.assertEqual(row.returncode, 0, row.stderr[-500:])
                    self.assertEqual(row.stdout, corpus.problems.reference(problem, data).encode())

    def test_erlang_profiles_compile_once_per_cell_and_only_force_the_interpreter_on_request(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            source = Path("sol.erl")
            for lang in ("erlang", "erlang-emu"):
                self.assertNotIn(lang, corpus.DEFAULT_LANGS)
                with self.subTest(lang=lang), patch.object(corpus, "compile_step") as compile_step:
                    command = corpus.LANGS[lang].build("kmp", source, out, [])
                    compile_step.assert_called_once_with(["erlc", "-o", str(out), str(source)], [])
                    self.assertEqual(command[0], "erl")
                    self.assertEqual(command[-8:], ["-pa", str(out), "-s", "sol", "main", "-s", "erlang", "halt"])
                    self.assertEqual("-emu_flavor" in command, lang == "erlang-emu")
                    self.assertEqual("emu = erlang:system_info(emu_flavor)." in command, lang == "erlang-emu")

    def test_shared_tier_generates_one_input_for_all_managed_languages(self):
        self.assertEqual(corpus.LANGS["pypy"].tier_for("deep_dfs"), "lite")
        self.assertEqual(corpus.LANGS["java"].tier_for("deep_dfs"), "full")
        languages = ["java", "erlang", "erlang-emu", "pypy", "node"]
        for tier in ("lite", "full"):
            with self.subTest(tier=tier), tempfile.TemporaryDirectory() as temp:
                with patch.object(corpus.problems, "generate", return_value=b"ababa\naba\n") as generate:
                    paths = corpus.prepare_inputs(SimpleNamespace(input_cache=Path(temp), tier=tier),
                                                  ["kmp"], languages)
                generate.assert_called_once_with("kmp", tier)
                self.assertEqual(set(paths), {("kmp", tier)})
                self.assertEqual(paths["kmp", tier][1], b"2 4\n")
                for lang in languages:
                    self.assertEqual(corpus.LANGS[lang].tier_for("deep_dfs", tier), tier)

    def test_java_profiles_use_distinct_class_space_flags(self):
        self.assertIn("java", corpus.DEFAULT_LANGS)
        self.assertNotIn("java-cds", corpus.DEFAULT_LANGS)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected = ["java", "-XX:ReservedCodeCacheSize=64m", "-XX:-UseCompressedClassPointers",
                        "-Xmx256m", "-Xss16384k", "-XX:MaxDirectMemorySize=16m", "-XX:MaxMetaspaceSize=64m",
                        "-Dfile.encoding=UTF-8", "-XX:+UseSerialGC", "-DONLINE_JUDGE=1"]
            for lang in ("java", "java-cds"):
                with self.subTest(lang=lang), patch.object(corpus, "compile_step"):
                    out = root / lang
                    out.mkdir()
                    command = corpus.LANGS[lang].build("bfs_grid", Path("Main.java"), out, [])
                    flags = expected.copy()
                    if lang == "java-cds":
                        flags[2] = "-XX:CompressedClassSpaceSize=64m"
                    self.assertEqual(command, [*flags, "-cp", str(out / "classes"), "Main"])

    def test_hotspot_evidence_uses_cell_options_environment_and_launcher(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            launcher = root / "my-jvm"
            launcher.write_text("""#!/bin/sh
test "$CONTEST_TEST" = selected && test -z "${JAVA_TOOL_OPTIONS+x}" || exit 3
echo 'int ActiveProcessorCount = -1 {product} {default}'
echo 'size_t InitialHeapSize := 33554432 {product} {ergonomic}'
echo 'size_t MaxHeapSize = 268435456 {product} {command line}'
echo 'size_t NewSize = 1048576 {product}'
echo 'size_t MaxNewSize = 2097152 {product}'
echo 'bool UseSerialGC = true {product}'
echo 'int UseAVX = 2 {product}'
echo '    Effective CPU Count: 1' >&2
echo 'openjdk version "17.0.21"' >&2
""")
            launcher.chmod(0o755)
            (root / "java").symlink_to(launcher)
            cpu = str(min(os.sched_getaffinity(0)))
            args = SimpleNamespace(output_dir=root, cpus=cpu, no_aslr=False, stack=corpus.stack_limit("unlimited"))
            with patch.dict(os.environ, {"JAVA_TOOL_OPTIONS": "-Xmx8m"}):
                env = corpus.clean_env({"PATH": str(root) + os.pathsep + os.environ["PATH"], "CONTEST_TEST": "selected"})
            cell = {"problem": "lcs", "lang": "java", "env": env,
                    "command": ["java", "-Xmx256m", "-cp", "classes", "Main"]}
            result = corpus.hotspot_config(args, cell)
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["launcher"], str(launcher))
            self.assertEqual(result["launcher_sha256"], hashlib.sha256(launcher.read_bytes()).hexdigest())
            self.assertEqual(result["command"], ["taskset", "-c", cpu, str(root / "java"), "-Xmx256m", "-cp",
                                                 "classes", "-XX:+PrintFlagsFinal", "-XshowSettings:system", "-version"])
            self.assertEqual(result["java_version"], "17.0.21")
            self.assertEqual(result["flags"]["InitialHeapSize"], 33554432)
            self.assertEqual(result["flags"]["ActiveProcessorCount"], -1)
            self.assertEqual(result["effective_cpu_count"], 1)
            self.assertEqual(result["collectors"], ["UseSerialGC"])
            self.assertEqual(result["flags"]["UseAVX"], 2)
            self.assertIsNone(result["flags"]["UseSVE"])
            raw = (root / result["output"]).read_bytes()
            self.assertIn(b"openjdk version", raw)
            self.assertEqual(result["output_sha256"], hashlib.sha256(raw).hexdigest())
            launcher.write_text("#!/bin/sh\necho other-vm; exit 0\n")
            self.assertEqual(corpus.hotspot_config(args, cell)["status"], "unsupported")
            launcher.write_text("#!/bin/sh\necho unsupported-option >&2; exit 2\n")
            result = corpus.hotspot_config(args, cell)
            self.assertEqual((result["exit"], result["status"]), (2, "failed"))
            cell["command"][0] = "no-such-contest-java"
            self.assertEqual(corpus.hotspot_config(args, cell)["status"], "unavailable")

    def test_hotspot_probe_runs_only_for_selected_java_cells_after_timing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "lcs").mkdir()
            for source in ("Main.java", "sol.py"):
                (root / "lcs" / source).touch()
            inputs = {("lcs", "lite"): (root / "unused", b"", "hash")}
            events = []

            def run(args, cell):
                events.append(("run", cell["lang"]))
                return {"problem": "lcs", "lang": cell["lang"], "errors": [], "warnings": []}, []

            def probe(args, cell):
                events.append(("probe", cell["lang"]))
                return {"status": "partial"}

            for enabled in (False, True):
                with self.subTest(enabled=enabled):
                    out = root / str(enabled)
                    events.clear()
                    with patch.object(corpus, "CONTEST", root), patch.object(corpus, "prepare_inputs", return_value=inputs), \
                            patch.object(corpus.shutil, "which", return_value="/usr/bin/mock"), \
                            patch.object(corpus.Lang, "build", return_value=["mock"]), \
                            patch.object(corpus, "contest_host_profile", return_value={}), \
                            patch.object(corpus, "run_cell", side_effect=run), \
                            patch.object(corpus, "hotspot_config", side_effect=probe), contextlib.redirect_stdout(io.StringIO()):
                        status = corpus.main(["--output-dir", str(out), "--native-only", "--tier", "lite", "--problem",
                                              "lcs", "--lang", "java", "--lang", "python", "--lang", "java-cds",
                                              *(["--hotspot-config"] if enabled else [])])
                    self.assertEqual(status, 0)
                    expected = [("run", name) for name in ("java", "python", "java-cds")]
                    if enabled:
                        expected += [("probe", "java"), ("probe", "java-cds")]
                    self.assertEqual(events, expected)
                    summaries = json.loads((out / "results.json").read_bytes())["summaries"]
                    self.assertEqual([s["lang"] for s in summaries if "hotspot_config" in s],
                                     ["java", "java-cds"] if enabled else [])

    def test_budget_receipt_matches_requested_limit_and_observed_work(self):
        for mode, work, reported, accepted in (
            ("budget-half", 101, 100, True), ("budget-half", 101, 7, False),
            ("budget-half", 100, 100, False),
            ("budget-large", 100, 100, True), ("budget-large", 100, 900, False),
            ("budget-large", 101, 100, False),
        ):
            with self.subTest(mode=mode, work=work, reported=reported):
                row = budget_row(mode, 100, reported, work)
                corpus.check(row, mode)
                self.assertEqual(not row["errors"], accepted, row["errors"])

    def test_missing_selected_submission_is_recorded_when_no_cell_can_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = root / "results"
            with patch.object(corpus, "CONTEST", root), patch.object(corpus, "prepare_inputs", return_value={}), \
                    patch.object(corpus.subprocess, "run", side_effect=OSError("probe unavailable")), \
                    contextlib.redirect_stdout(io.StringIO()):
                status = corpus.main(["--native-only", "--sdk", temp, "--client", temp, "--runner-bin", temp,
                                      "--output-dir", str(out), "--lang", "python", "--problem", "lcs"])
            self.assertEqual(status, 1)
            result = json.loads((out / "results.json").read_text())
            self.assertEqual(result["summaries"], [])
            self.assertEqual(result["host_profile"], {"error": "probe unavailable"})
            failure, = result["build_failures"]
            self.assertEqual((failure["problem"], failure["lang"]), ("lcs", "python"))
            self.assertIn("sol.py", failure["error"])

    def test_host_probe_uses_the_submissions_cpu_list_and_personality(self):
        profile = {"affinity": [2, 4], "cpus": [{"processor": "2"}, {"processor": "4"}]}
        observed = subprocess.CompletedProcess([], 0, json.dumps(profile), "")
        with patch.object(corpus.subprocess, "run", return_value=observed) as run:
            self.assertEqual(corpus.contest_host_profile("2-5:2", True), profile)
        self.assertEqual(run.call_args.args[0][:6], ["setarch", "x86_64", "-R", "taskset", "-c", "2-5:2"])

    def test_native_snapshots_carry_one_profile_and_keep_the_existing_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "lcs").mkdir()
            (root / "lcs/sol.py").write_text("print(42)\n")
            stdin = root / "input"
            stdin.write_bytes(b"")
            out = root / "results"
            results = out / "results.json"
            inputs = {("lcs", "lite"): (stdin, b"42\n", "input-hash")}
            initial = []
            original = corpus.run_cell

            def read_initial_then_run(args, cell):
                initial.append(json.loads(results.read_bytes()))
                return original(args, cell)

            cpu = min(os.sched_getaffinity(0))
            with patch.object(corpus, "CONTEST", root), patch.object(corpus, "prepare_inputs", return_value=inputs), \
                    patch.object(corpus, "contest_host_profile", wraps=corpus.contest_host_profile) as probe, \
                    patch.object(corpus, "run_cell", side_effect=read_initial_then_run), \
                    contextlib.redirect_stdout(io.StringIO()):
                status = corpus.main(["--native-only", "--output-dir", str(out), "--tier", "lite",
                                      "--lang", "python", "--problem", "lcs",
                                      "--cpus", str(cpu)])
            final = json.loads(results.read_bytes())
            self.assertEqual(status, 0)
            probe.assert_called_once_with(str(cpu), False)
            self.assertEqual(initial[0]["rows"], [])
            profile = initial[0]["host_profile"]
            self.assertEqual(final["host_profile"], profile)
            self.assertEqual(profile["affinity"], [cpu])
            selected, = profile["cpus"]
            self.assertEqual(selected["processor"], str(cpu))
            self.assertTrue(selected["model name"])
            self.assertTrue(selected["flags"])
            self.assertEqual(final["schema"], 1)
            self.assertEqual(final["settings"]["cpus"], str(cpu))
            self.assertEqual(final["settings"]["tier"], "lite")
            row, = final["rows"]
            self.assertEqual((row["mode"], row["output_ok"], row["exit"]), ("native", True, 0))
            self.assertGreater(row["minor_faults"], 0)
            self.assertGreaterEqual(row["major_faults"], 0)


if __name__ == "__main__":
    unittest.main()
