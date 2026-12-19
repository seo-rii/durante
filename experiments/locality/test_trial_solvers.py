"""Verify small solver controls and failure handling without building or running guests."""
from itertools import combinations
from math import comb, dist, gcd
from random import Random
from struct import unpack
from subprocess import CompletedProcess, TimeoutExpired
from unittest import TestCase
from unittest.mock import ANY, patch

from . import bundles, echo, reach, skyline, tiles, trial_solvers as solvers
from collect import Invalid


class SolverChecks(TestCase):
    def test_independent_controls(self):
        studies = solvers.trial_replay.TRANSFER
        extension = solvers.trial_replay.EXTENSION
        holdout = solvers.trial_replay.HOLDOUT
        self.assertTrue(studies.keys().isdisjoint(extension))
        self.assertTrue(holdout.keys().isdisjoint(studies | extension))
        self.assertEqual(solvers.STUDIES, studies | extension | holdout)
        self.assertEqual(solvers.SMALL.keys(), solvers.STUDIES.keys())
        self.assertEqual(sum(len(s.commands) for s in studies.values()), 20)
        self.assertEqual(sum(len(s.commands) for s in extension.values()), 12)
        self.assertEqual(sum(len(s.commands) for s in holdout.values()), 20)
        known = dict(border=[1, 0, 3, 2], digits=[0, 99_999_999], ranking=[0, 0, 3, 10],
                     islands=[0, 1, 2, 2], bundles=[0, 1_000_000, 30, 30], closure=[0, 0, 6, 15],
                     skyline=[0, 999999, 12, 15], divisor=[1, 26, 2**31 + 1, 3 * (2**32 - 1)],
                     tiles=[8, 9, 23, 36864], radius=[0, 2, 4, 2], reach=[0, 0, 1, 4])
        for name, generate in solvers.SMALL.items():
            with self.subTest(problem=name):
                samples = list(generate(Random(solvers.SEED)))
                self.assertEqual(len(samples), 20)
                self.assertEqual(len(set(data for data, _ in samples)), 20)
                self.assertEqual(samples, list(generate(Random(solvers.SEED))))
                if name in known:
                    reference = known[name]
                    self.assertEqual([answer for _, answer in samples[:len(reference)]], reference)
                if name == "digits":
                    self.assertGreater(samples[3][1], 2**32)
                if name == "range_min":
                    data, answer = samples[0]
                    self.assertEqual(unpack("<5I", data), (1, 1, 0xffffffff, 0, 1))
                    expected = ((14695981039346656037 ^ 0xffffffff) * 1099511628211) % 2**64
                    self.assertEqual(answer, expected)

    def test_each_interval_once(self):
        for data, expected in solvers.ranges(Random(solvers.SEED)):
            n, q, *words = unpack(f"<{len(data)//4}I", data)
            bounds = list(zip(words[n::2], words[n+1::2], strict=True))
            self.assertEqual(q, len(bounds))
            self.assertCountEqual(bounds, [(i, j) for i in range(n) for j in range(i + 1, n + 1)])
            self.assertEqual(expected, solvers.checksum(min(words[i:j]) for i, j in bounds))

    def test_convolutions(self):
        lengths = set()
        for data, expected in solvers.convolutions(Random(solvers.SEED)):
            n, m, *values = map(int, data.split())
            self.assertEqual(len(values), n + m)
            self.assertTrue(all(-31 <= x <= 31 for x in values))
            self.assertEqual(int(echo.answer(values[:n], values[n:])), expected)
            lengths.add(n + m - 1)
        for size in (16, 32, 64, 128, 256):
            self.assertTrue({size - 1, size, size + 1} <= lengths)

    def test_merge_partitions(self):
        for data, expected in solvers.merges(Random(solvers.SEED)):
            n, *values = map(int, data.split())
            self.assertEqual(len(values), n)
            self.assertTrue(all(1 <= x <= 999999 for x in values))
            self.assertEqual(int(bundles.answer(values)), expected)

    def check_dag(self, data, expected):
        header, *lines = data.splitlines()
        n, m = map(int, header.split())
        edges = {tuple(map(int, line.split())) for line in lines}
        self.assertEqual(len(lines), m)
        self.assertEqual(len(edges), m)
        # Each incoming origin reaches the end of an edge, as does the current vertex.
        origins = [0] * n
        for u, v in sorted(edges):
            self.assertTrue(0 <= u < v < n)
            origins[v] |= origins[u] | (1 << u)
        self.assertEqual(sum(mask.bit_count() for mask in origins), expected)

    def test_unordered_edges(self):
        for data, expected in solvers.dags(Random(solvers.SEED)):
            self.check_dag(data, expected)

    def test_extension_limits(self):
        data, expected = solvers.largest("echo")
        n, m, *values = map(int, data.split())
        self.assertEqual((n, m, len(values)), (65536, 608, 66144))
        self.assertEqual(int(echo.answer(values[:n], values[n:])), expected)
        data, expected = solvers.largest("bundles")
        n, *values = map(int, data.split())
        self.assertEqual((n, len(values), set(values)), (192000, 192000, {999999}))
        self.assertGreater(expected, 2**32)
        self.assertEqual(int(bundles.answer(values)), expected)
        data, expected = solvers.largest("closure")
        self.assertTrue(data.startswith(b"8192 65536\n"))
        self.assertEqual(expected, 81920)
        self.check_dag(data, expected)

    def test_holdout_oracles(self):
        for data, expected in solvers.histograms(Random(solvers.SEED)):
            n, *bars = map(int, data.split())
            self.assertEqual(len(bars), n)
            self.assertEqual(skyline.area(bars), expected)
        for data, expected in solvers.divisors(Random(solvers.SEED)):
            n, *fields = map(int, data.split())
            self.assertEqual(len(fields), 2 * n)
            pairs = zip(fields[::2], fields[1::2], strict=True)
            self.assertEqual(sum(i * gcd(a, b) for i, (a, b) in enumerate(pairs, 1)), expected)
        for data, expected in solvers.squares(Random(solvers.SEED)):
            header, *rows = data.splitlines()
            h, w, k = map(int, header.split())
            self.assertEqual(len(rows), h)
            self.assertTrue(all(len(row) == w and row.isdigit() for row in rows))
            self.assertEqual(int(tiles.answer(rows, k)), expected)
        for data, expected in solvers.circles(Random(solvers.SEED)):
            header, *rows = data.splitlines()
            n, r = map(int, header.split())
            points = [tuple(map(int, row.split())) for row in rows]
            self.assertEqual(len(points), n)
            self.assertEqual(sum(dist(a, b) <= r for a, b in combinations(points, 2)), expected)
        for data, expected in solvers.subsets(Random(solvers.SEED)):
            n, limit, *weights = map(int, data.split())
            self.assertEqual(len(weights), n)
            self.assertEqual(reach.count(limit, weights), expected)

    def test_holdout_limits(self):
        data, expected = solvers.largest("skyline")
        self.assertTrue(data.startswith(b"262144\n"))
        self.assertEqual(data.count(b"999999"), 262144)
        self.assertEqual(expected, 262144 * 999999)
        data, expected = solvers.largest("divisor")
        self.assertEqual(len(data), 2 << 20)
        self.assertTrue(data.startswith(b"65536\n"))
        self.assertEqual(data.count(b"4294967295 4294967295\n"), 65536)
        self.assertEqual(expected, 9_223_512_772_195_614_720)
        data, expected = solvers.largest("tiles")
        header, *rows = data.splitlines()
        self.assertEqual(header, b"256 4096 64")
        self.assertEqual(len(rows), 256)
        self.assertTrue(all(len(row) == 4096 for row in rows))
        self.assertTrue(all(row.endswith(b"9" * 64) for row in rows[-64:]))
        self.assertEqual(sum(row.count(b"9") for row in rows) * 9, expected)
        data, expected = solvers.largest("radius")
        header, *rows = data.splitlines()
        self.assertEqual(header, b"4096 3000000")
        self.assertEqual(len(rows), 4096)
        self.assertEqual(set(rows), {b"-1000000 -1000000", b"1000000 1000000"})
        self.assertEqual(expected, comb(4096, 2))
        data, expected = solvers.largest("reach")
        n, limit, *weights = map(int, data.split())
        self.assertEqual((n, len(weights), limit, max(weights)), (448, 448, 65599, 65599))
        self.assertEqual(reach.count(limit, weights), expected)

    def test_verify_before_launch(self):
        study = solvers.trial_replay.TRANSFER["border"]
        plan = study.plan()
        with patch.object(solvers.trial, "prepare") as prepare, \
                patch.object(solvers, "check_output") as check, \
                patch.object(solvers, "largest", return_value=(b"zz\nzz\n", 1)):
            for field in ("sources", "builds"):
                prepare.return_value = (dict(plan, **{field: {}}), {})
                with self.assertRaisesRegex(Invalid, "registered"):
                    solvers.check_problem("border", study)
            check.assert_not_called()
            prepare.return_value = (plan, {})
            score = solvers.check_problem("border", study)
            self.assertEqual(score["executions"], 84)
            self.assertEqual(check.call_count, 84)
            self.assertEqual({call.args[0].name for call in check.call_args_list}, study.commands.keys())
            prepare.assert_called_with(ANY, plan["sources"], study.commands, ())
            with patch.object(solvers, "largest", return_value=(b"z\nz\n", 1)):
                with self.assertRaisesRegex(Invalid, "repeated"):
                    solvers.check_problem("border", study)
            self.assertEqual(check.call_count, 84)

    def test_exact_exit_and_stdout(self):
        with patch.object(solvers.subprocess, "run") as run:
            run.return_value = CompletedProcess([], 0, b"1\n", b"")
            solvers.check_output("guest", b"z\nz\n", 1, "case")
            run.assert_called_once_with(["guest"], input=b"z\nz\n", capture_output=True, timeout=20)
            for status, out, err in ((1, b"1\n", b""), (-9, b"1\n", b""), (0, b"1", b""),
                                     (0, b"0\n", b""), (0, b"1\n", b"warning")):
                run.return_value = CompletedProcess([], status, out, err)
                with self.subTest(status=status, stdout=out, stderr=err):
                    with self.assertRaisesRegex(Invalid, "case"):
                        solvers.check_output("guest", b"z\nz\n", 1, "case")
            run.side_effect = TimeoutExpired(["guest"], 20)
            with self.assertRaisesRegex(Invalid, "timeout"):
                solvers.check_output("guest", b"z\nz\n", 1, "case")
