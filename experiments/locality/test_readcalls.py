"""Check the shared byte stream, buffer boundaries and read failures."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import readcalls as study
from collect import Invalid


class ReadCalls(TestCase):
    def test_registered_streams(self):
        plan = study.STUDY.plan()
        prefix = b""
        for n, (center, half) in zip(study.SIZES, study.RUNS, strict=True):
            wire, answer = study.generate(n)
            self.assertTrue(wire.endswith(b"\n"))
            bits = wire[:-1]
            self.assertTrue(bits.startswith(prefix))
            self.assertEqual((len(bits), set(bits)), (n, {48, 49}))
            self.assertEqual(center % 4096, 0)
            self.assertEqual(bits[center - half - 1:center + half + 1], b"0" + b"1" * (2 * half) + b"0")
            self.assertEqual(bits.count(b"1" * (2 * half)), 1)
            self.assertNotIn(b"1" * (2 * half + 1), bits)
            self.assertEqual(answer, f"{2 * half}\n".encode("ascii"))
            self.assertEqual(plan["samples"][str(n)], dict(size=n + 1, stdin=study.trial.benchmark.sha(wire),
                                                           stdout=study.trial.benchmark.sha(answer)))
            prefix = bits
        with self.assertRaises(Invalid):
            study.generate(4096)

    def test_comparisons_and_schedule(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, k): n for label in labels for k, n in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in study.trial.CPUS:
            self.assertEqual(Counter(study.schedule(cpu)), expected)

        def collect(_, pairs, *, choices=False):
            return list(pairs)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        self.assertEqual(groups["methods"], [(f"{c}-byte/{n}", f"{c}-buffer/{n}")
                                             for c, n in product(study.COMPILERS, study.SIZES)])
        self.assertEqual(groups["methods"], groups["by_compiler"]["gcc"] + groups["by_compiler"]["clang"])
        self.assertEqual(groups["sizes"], [(f"{b}/{n}", f"{b}/{m}")
                                           for b, (n, m) in product(study.BUILDS, pairwise(study.SIZES))])

    @skipUnless(which("g++") and which("clang++"), "requires GCC and Clang")
    def test_native_boundaries(self):
        examples = [(b"0", 0), (b"1", 1), (b"00011110011", 4), (b"1" * 131089, 131089)]
        examples.extend((b"0" * k + b"111111", 6) for k in (4090, 4091, 4095, 4096, 8190))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("readcalls.cpp",), study.COMMANDS, ())
            for build in study.BUILDS:
                for bits, answer in examples:
                    p = subprocess.run([root / build], input=bits + b"\n", capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (0, f"{answer}\n".encode("ascii"), b""), (build, len(bits)))
                for wire in (b"", b"\n", b"101", b"102\n", b"00\n1", b"0\n\n", b"1" * 131090 + b"\n"):
                    p = subprocess.run([root / build], input=wire, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (build, len(wire)))
                    self.assertEqual(p.stdout, b"")

    @skipUnless(which("g++"), "requires GCC")
    def test_interrupted_and_short_reads(self):
        wrapper = br"""
#include <cerrno>
#include <cstdlib>
#include <unistd.h>
extern "C" ssize_t __real_read(int, void *, size_t);
extern "C" ssize_t __wrap_read(int fd, void *buf, size_t size) {
    static unsigned calls = 0;
    if (fd != 0 || size != 4096) { errno = EINVAL; return -1; }
    ++calls;
    if (calls == 1 || calls == 3) { errno = EINTR; return -1; }
    const ssize_t n = __real_read(fd, buf, 3);
    if (n == 0 && std::getenv("FAIL_AT_END")) { errno = EIO; return -1; }
    return n;
}
"""
        with TemporaryDirectory() as tmp:
            command = study.COMMANDS["gcc-buffer"]
            subprocess.run([*command[:-1], study.model.HERE / command[-1], "-Wl,--wrap=read", "-x", "c++", "-"],
                           input=wrapper, cwd=tmp, check=True, timeout=30)
            for fail in (False, True):
                p = subprocess.run([Path(tmp) / "a.out"], input=b"011111110\n", capture_output=True,
                                   env={"FAIL_AT_END": "1"} if fail else {}, timeout=10)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b"") if fail else (0, b"7\n", b""))
