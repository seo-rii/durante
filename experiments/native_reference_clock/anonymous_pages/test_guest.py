from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import guest


def py(code):
    return [sys.executable, "-I", "-S", "-c", code]


@unittest.skipUnless(Path("/proc/self/statm").is_file(), "requires Linux procfs")
class SampledGuestTest(unittest.TestCase):
    def test_unavailable_zero_and_private_pages(self):
        for data in (b"", b"0 0 0", b"12 5", b"8 2 3", b"8 -1 0", b"8 2 x", b"1 3 -1"):
            self.assertIsNone(guest.anon_kib(data, 4))
        self.assertEqual(guest.anon_kib(b"20 10 10 0 0 0 0", 4), 0)
        self.assertEqual(guest.anon_kib(b"20 10 4 0 0 0 0", 4), 24)

    def test_measures_private_and_file_backing_with_wait4(self):
        code = """
import mmap, os, sys, time
fd = os.open("file", os.O_RDONLY) if sys.argv[1] == "file" else -1
flags = mmap.MAP_SHARED if fd >= 0 else mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS
prot = mmap.PROT_READ if fd >= 0 else mmap.PROT_READ | mmap.PROT_WRITE
size = 24 * 1024 * 1024
mapping = mmap.mmap(fd, size, flags=flags, prot=prot)
if fd < 0:
    for i in range(0, size, 4096): mapping[i] = 1
else:
    for i in range(0, size, 4096): _ = mapping[i]
time.sleep(.08)
print("ok")
"""
        out = sha256(b"ok\n").hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (root / "file").open("wb") as stream:
                stream.truncate(24 * 1024 * 1024)
            private = guest.measure([*py(code), "anon"], b"", root, out)
            backed = guest.measure([*py(code), "file"], b"", root, out)
        self.assertGreater(private["sampled_anon_rss_peak_kib"] - backed["sampled_anon_rss_peak_kib"], 16 * 1024)
        for m in (private, backed):
            self.assertEqual(m["stdout_sha256"], out)
            self.assertEqual(m["returncode"], 0)
            self.assertEqual(m["cpu_ns"], m["user_ns"] + m["system_ns"])
            self.assertGreater(m["cpu_ns"], 0)
            self.assertGreater(m["minor_faults"], 0)
            self.assertGreaterEqual(m["major_faults"], 0)
            self.assertGreater(m["peak_rss_kib"], 0)
            self.assertGreater(m["sample_count"], 2)
            self.assertEqual(m["sample_interval_ns"], 1_000_000)
            self.assertGreater(m["sample_max_gap_ns"], 0)

    def test_zero_and_missing_are_distinct_on_exit(self):
        for value in (None, 0):
            with self.subTest(value=value), patch.object(guest, "anon_kib", return_value=value):
                with subprocess.Popen(py("import time; time.sleep(.04)")) as proc:
                    _, row = guest.wait_sampled(proc, time.monotonic_ns() + 5_000_000_000)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(row["sampled_anon_rss_peak_kib"], value)
                if value is None:
                    self.assertEqual(row["sample_count"], 0)
                    self.assertIsNone(row["sample_max_gap_ns"])
                else:
                    self.assertGreater(row["sample_count"], 0)
                    self.assertGreater(row["sample_max_gap_ns"], 0)

    def test_observer_cmdline_never_contributes_a_sample(self):
        original = Path.read_bytes

        def read(path):
            return b"observer\x00--root\x00panel\x00" if path.name == "cmdline" else original(path)

        with patch.object(Path, "read_bytes", read), patch.object(guest, "anon_kib") as parse:
            with subprocess.Popen(py("import time; time.sleep(.03)")) as proc:
                _, row = guest.wait_sampled(proc, time.monotonic_ns() + 5_000_000_000)
        parse.assert_not_called()
        self.assertIsNone(row["sampled_anon_rss_peak_kib"])

    def test_watchdog_reaps_leader_and_rejects_wrong_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code = "import os,time; open('pid','w').write(str(os.getpid())); time.sleep(10)"
            with patch.object(guest, "WALL_LIMIT_NS", 500_000_000):
                with self.assertRaises(TimeoutError):
                    guest.measure(py(code), b"", root, sha256(b"").hexdigest())

            pid = (root / "pid").read_text()
            self.assertFalse(Path("/proc", pid).exists())
            for code in ("print('wrong')", "import sys; sys.exit(1)", "import sys; sys.stderr.write('error')"):
                with self.subTest(code=code), self.assertRaises(RuntimeError):
                    guest.measure(py(code), b"", root, sha256(b"").hexdigest())

class EnrollmentTest(unittest.TestCase):
    def test_eight_submissions_bind_executables_sources_and_answers(self):
        def file_sha(path):
            return sha256(path.read_bytes()).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "runtime"
            exe.write_bytes(b"runtime fixture")
            programs = {"jvm": "bin/Main.class", "beam": "bin/sol.beam",
                        "pypy": "src/solve.py", "js": "src/solve.js"}

            def commands(folder):
                return {lang: ([str(exe), "vm_suite" if lang == "beam" else str(folder / program)],
                               [], exe, "bin/vm_suite.beam" if lang == "beam" else program)
                        for lang, program in programs.items()}

            files = {}
            targets = []
            for problem in guest.PROBLEMS:
                names = {*programs.values(), "src/Main.java", "src/sol.erl", "input", "expected"}
                for name in names:
                    relative = f"{problem}/{name}"
                    path = root / relative
                    path.parent.mkdir(exist_ok=True, parents=True)
                    path.write_bytes(relative.encode())
                    files[relative] = file_sha(path)
                for lang, program in programs.items():
                    data = f"{problem}/input"
                    answer = f"{problem}/expected"
                    compiled = f"{problem}/{program}"
                    targets.append(dict(case=f"{lang}-contest-{problem}", runtime=lang, input=data, expected=answer,
                                        program=compiled, source_sha256=files[f"{problem}/src/{guest.SOURCES[lang]}"],
                                        program_sha256=files[compiled], input_sha256=files[data], stdout_sha256=files[answer]))
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps(dict(files=files, targets=targets)))

            def panel():
                return SimpleNamespace(cases={}, targets=[], identity={"runtime_sha256": dict.fromkeys(programs, file_sha(exe))})

            modules = {"native_guest": SimpleNamespace(checked_path=lambda folder, name: folder / name, file_sha=file_sha),
                       "managed_guest": SimpleNamespace(runtime_commands=commands)}
            with patch.dict(sys.modules, modules):
                enrolled = panel()
                guest.add_contest(enrolled, root)
                self.assertEqual(len(enrolled.cases), 16)
                self.assertEqual(len(enrolled.targets), 8)
                self.assertEqual(enrolled.identity["contest_manifest_sha256"], file_sha(manifest))
                for problem in guest.PROBLEMS:
                    for lang in programs:
                        key = f"{lang}-contest-{problem}"
                        self.assertEqual(enrolled.cases["off/" + key], enrolled.cases["default/" + key])
                    self.assertIn("sol", enrolled.cases[f"off/beam-contest-{problem}"][0])
                targets[0]["source_sha256"] = "0" * 64
                manifest.write_text(json.dumps(dict(files=files, targets=targets)))
                with self.assertRaisesRegex(ValueError, "enrollment mismatch"):
                    guest.add_contest(panel(), root)



if __name__ == "__main__":
    unittest.main()
