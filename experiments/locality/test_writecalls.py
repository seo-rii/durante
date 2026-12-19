"""Check the state trace, output boundaries, interrupted writes and short writes."""
from collections import Counter
from itertools import accumulate, pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import writecalls as study
from collect import Invalid


class WriteCalls(TestCase):
    def test_registered_traces(self):
        plan = study.STUDY.plan()
        self.assertEqual(plan["seed"], study.SEED)
        prefix = b""
        for n in study.SIZES:
            wire, answer = study.generate(n)
            self.assertLess(n, study.trial.benchmark.overhead.MAX_CAPTURE)
            self.assertTrue(wire.startswith(prefix))
            self.assertEqual((len(wire), wire[-1:], set(wire[:-1])), (n, b"\n", {48, 49}))
            changes = accumulate(bit == 49 for bit in wire[:-1])
            self.assertEqual(answer, bytes(48 + v % 2 for v in changes) + b"\n")
            self.assertEqual(plan["samples"][str(n)], dict(size=n, stdin=study.trial.benchmark.sha(wire),
                                                           stdout=study.trial.benchmark.sha(answer)))
            prefix = wire[:-1]
        for invalid in (4096.0, 8192, 49153):
            with self.assertRaises(Invalid):
                study.generate(invalid)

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
        examples = [(b"0", b"0"), (b"1", b"1"), (b"110101", b"100110")]
        examples.extend((b"1" * n, (b"10" * (n // 2) + b"1")[:n]) for n in (4094, 4095, 4096, 4097, 49151))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("writecalls.cpp",), study.COMMANDS, ())
            for build in study.BUILDS:
                for bits, answer in examples:
                    p = subprocess.run([root / build], input=bits + b"\n", capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, answer + b"\n", b""), (build, len(bits)))
                for wire in (b"", b"\n", b"101", b"012\n", b"00\n1", b"0\n\n", b"0" * 49152 + b"\n"):
                    p = subprocess.run([root / build], input=wire, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (build, len(wire)))
                    self.assertEqual(p.stdout, b"")

    @skipUnless(which("g++"), "requires GCC")
    def test_interrupted_and_short_writes(self):
        wrapper = br"""
#include <cerrno>
#include <cstdlib>
#include <unistd.h>
extern "C" ssize_t __real_write(int, const void *, size_t);
extern "C" ssize_t __wrap_write(int fd, const void *buf, size_t size) {
    static size_t remaining = 4098;
    static int calls = 0;
#ifdef BUFFERED
    constexpr size_t chunk = 4096;
#else
    constexpr size_t chunk = 1;
#endif
    if (fd != 1 || size != (remaining < chunk ? remaining : chunk)) { errno = EINVAL; return -1; }
    if (++calls == 1 || calls == 3) { errno = EINTR; return -1; }
    if (calls == 4 && std::getenv("ZERO")) return 0;
    if (calls == 4 && std::getenv("ERROR")) { errno = EIO; return -1; }
    const ssize_t n = __real_write(fd, buf, size > 21 ? 21 : size);
    if (n > 0) remaining -= n;
    return n;
}
"""
        wire, answer = b"1" * 4097 + b"\n", b"10" * 2048 + b"1\n"
        with TemporaryDirectory() as tmp:
            for method, prefix in (("byte", 1), ("buffer", 21)):
                command = study.COMMANDS["gcc-" + method]
                subprocess.run([*command[:-1], study.model.HERE / command[-1], "-Wl,--wrap=write", "-x", "c++", "-"],
                               input=wrapper, cwd=tmp, check=True, timeout=30)
                for fail in ("", "ZERO", "ERROR"):
                    p = subprocess.run([Path(tmp) / "a.out"], input=wire, capture_output=True,
                                       env={fail: "1"} if fail else {}, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (1, answer[:prefix], b"") if fail else (0, answer, b""), (method, fail))
