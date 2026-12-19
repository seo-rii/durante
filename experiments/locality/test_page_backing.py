"""Check the native color control and its six-treatment crossover."""
from collections import Counter
from itertools import pairwise, permutations
import os
from pathlib import Path
import platform
from shutil import which
from struct import unpack
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import page_backing as study
from collect import Invalid


class PageBacking(TestCase):
    def test_order_balances_positions_and_predecessors(self):
        self.assertEqual(study.schedule(0), study.schedule(2)[::-1])
        for n in study.colors.SIZES:
            arms = [arm[1:] for arm in study.schedule(0) if arm[0] == n]
            rounds = [arms[i:i + 6] for i in range(0, len(arms), 6)]
            self.assertEqual(len(rounds), 6)
            for order in (*rounds, *zip(*rounds, strict=True)):
                self.assertCountEqual(order, study.ARMS)
            pairs = Counter(pair for order in rounds for pair in pairwise(order))
            self.assertEqual(pairs, dict.fromkeys(permutations(study.ARMS, 2), 1))

    def test_same_answer_and_histogram_at_both_spacings(self):
        for n, pages in zip(study.colors.SIZES, (2591, 4095, 4096), strict=True):
            dense, dispersed = [study.fixture(n, layout) for layout in study.colors.ORDERS]
            self.assertEqual(dense[1:3], dispersed[1:3])
            self.assertEqual((dense[3], dispersed[3]), (4, pages))
            self.assertEqual(sum(unpack("<4096I", dense[2])), n)

    def test_offline_checks_schedule_identity_backing_and_clock(self):
        plan = study.registration()
        phase = dict(cpu_ns=1234, user_ns=1000, system_ns=0, minor=4, major=0)
        rows = []
        for cpu in study.trial.CPUS:
            for n, layout, mode in study.schedule(cpu):
                sample = plan["cases"][f"{n}/{layout}"]
                rows.append(dict(cpu=cpu, n=n, layout=layout, advice=mode, counts=sample["counts"],
                                 answer=sample["stdout"], rss_kib=4 * sample["write_pages"], huge_kib=0,
                                 write=phase, read=phase))
        host = dict(kernel="kernel", machine="machine", policy=dict(enabled="default", defrag="defer"))
        data = dict(host=host, plan=plan, rows=rows)
        result = study.score(data)
        self.assertEqual(result["launches"], 216)
        self.assertEqual(len(result["medians"]), 36)
        for row in result["medians"].values():
            self.assertEqual((row["repeats"], row["total_cpu_ns"]), (6, 2468))
        changed = [dict(rows[0], **edits) for edits in (
            dict(cpu=False), dict(answer="bad"), dict(counts="bad"), dict(huge_kib=2048),
            dict(write=dict(phase, major=-1)), dict(read=dict(phase, cpu_ns=0)), dict(rss_kib=4))]
        for bad in (rows[:-1], rows[::-1], *([r, *rows[1:]] for r in changed)):
            with self.assertRaises(Invalid):
                study.score(dict(data, rows=bad))
        with self.assertRaises(Invalid):
            study.score(dict(data, plan=dict(plan, binary="bad")))

    def test_capture_restores_affinity_on_error(self):
        prior = {0, 2, 5}
        with patch.object(study.os, "sched_getaffinity", return_value=prior), \
             patch.object(study.os, "sched_setaffinity") as pin, patch.object(study, "build"), \
             patch.object(study.Path, "read_text", return_value="policy"), \
             patch.object(study.benchmark.overhead, "host_identity", side_effect=OSError("failed")), \
             self.assertRaisesRegex(OSError, "failed"):
            study.capture()
        pin.assert_called_with(0, prior)


@skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64" and which("cc"),
            "requires Linux x86-64 and cc")
class Native(TestCase):
    def test_file_mapping_and_output(self):
        prior = os.sched_getaffinity(0)
        self.addCleanup(os.sched_setaffinity, 0, prior)
        cpu = min(prior)
        os.sched_setaffinity(0, {cpu})
        binary = study.build(Path(self.enterContext(TemporaryDirectory())))
        for n, layout in study.colors.SAMPLES:
            for mode in study.MODES:
                row = study.measure(binary, cpu, n, layout, mode)
                self.assertLessEqual(row["huge_kib"], row["rss_kib"])
                self.assertLessEqual(row["rss_kib"], 16384)
                if mode == "nohugepage":
                    self.assertEqual(row["huge_kib"], 0)
                for phase in ("write", "read"):
                    self.assertEqual(set(row[phase]), set(study.FIELDS))
                    self.assertGreater(row[phase]["cpu_ns"], 0)
        for mode, stdin in (("other", b"4096 4096 1 0"), ("default", b"4096 4096 1025 0")):
            proc = subprocess.run([binary, mode], input=stdin, capture_output=True, timeout=5)
            self.assertGreater(proc.returncode, 0)
            self.assertFalse(proc.stdout)
