"""Keep the registered order, installed receipts and bare measurements distinct."""
from collections import Counter
from contextlib import redirect_stderr
from copy import deepcopy
from dataclasses import replace
import gzip
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import long_worker, trial_installed as trial, trial_v15r1
from collect import Invalid


class Installed(TestCase):
    def test_group_schedules_are_disjoint_and_each_method_still_moves(self):
        sizes = dict(original=156, trial=248, extension=144, holdout=240, arithmetic=96, access=112,
                     transfers=48, arrays=40, records=24, routes=48, queries=48, lineage=24, strings=48,
                     searches=48, workloads=48, scans=48, structures=48, grids=48, challenges=96, arrangements=48)
        self.assertEqual(trial.GROUPS.keys(), sizes.keys())
        self.assertEqual(trial.GROUP_PINS.keys(), sizes.keys())
        for name, size in sizes.items():
            first, second = [trial.schedule(cpu, name) for cpu in trial.CPUS]
            self.assertEqual(len(first), size * 2)
            self.assertEqual(second, first[size:] + first[:size])
            self.assertEqual(second, list(trial.pairs(first, True)))
        self.assertEqual(len(trial.enrolled(trial.GROUPS)), 1660)
        with patch.dict(trial.GROUPS, access=trial.BATCHES):
            with self.assertRaisesRegex(Invalid, "duplicate request"):
                next(trial.captures(all_groups=True))
        with self.assertRaisesRegex(Invalid, "group"):
            trial.schedule(0, "../trial")

    def test_preparation_reuses_compact_passes_in_opposite_order(self):
        # Use short packet bodies and the actual gzip reader and hash checks.
        packets, batches = {}, []
        for batch in trial.GROUPS["access"]:
            rows = []
            for method in ("first", "second"):
                key = batch.prefix + "/" + method
                rows.append(dict(case=key, packet=trial.limits.worker.digest(key.encode())))
            packets[batch.prefix] = rows
            batches.append(replace(batch, registration=trial.model.fingerprint(rows)))

        def generate(path, batch):
            rows = packets[batch.prefix]
            with gzip.open(path, "xb") as stream:
                for row in rows:
                    stream.write(row["case"].encode() + b"\n")
            return rows

        with TemporaryDirectory() as tmp, patch.dict(trial.GROUPS, access=tuple(batches)), \
                patch.object(trial.limits, "registered", lambda batch: packets[batch.prefix]), \
                patch.object(trial.limits, "generate", generate):
            directory = Path(tmp) / "schedules"
            trial.prepare(directory, "access")
            shared = Path(tmp) / "single.jsonl.gz"
            trial_v15r1.prepare(shared, "access")
            with self.assertRaises(FileExistsError):
                trial_v15r1.prepare(shared, "access")
            for cpu in trial.CPUS:
                path = directory / f"cpu{cpu}.jsonl.gz"
                trial.limits.check(path, trial.schedule(cpu, "access"))
                rows = []
                with gzip.open(shared, "rb") as packets_in, \
                        patch.object(long_worker, "replay_registered", side_effect=rows.extend):
                    long_worker.replay_alternating(packets_in, cpu)
                self.assertEqual(b"".join(rows), gzip.decompress(path.read_bytes()))
                with self.assertRaisesRegex(Invalid, "order"):
                    trial.limits.check(path, trial.schedule(2 - cpu, "access"))

    def test_only_scoring_and_reporting_can_span_groups(self):
        for args in (["--all", "--group", "trial"], ["--all", "--check", "x", "--cpu", "0"],
                     ["--all", "--prepare", "x"], ["--all", "--pack", "x"],
                     ["--gaps", "--submissions"], ["--gaps", "--reports"]):
            with patch.object(trial.sys, "argv", ["trial_installed", *args]), redirect_stderr(StringIO()), \
                    self.assertRaises(SystemExit) as error:
                trial.main()
            self.assertEqual(error.exception.code, 2)

    def test_combined_score_uses_one_campaign_including_the_original_receipts(self):
        from . import phase_replay, phase_summary

        registered = {b.prefix: b for batches in trial.GROUPS.values() for b in batches}
        registered["transfer"] = registered.pop("trial")  # Campaign keys can differ from archive prefixes.
        direct = {key: dict(candidate=trial.replay.trial.WRITEBACK, prefix=b.prefix) for key, b in registered.items()}
        readings = [(cpu, [], {name: [{}, {}]}) for name in trial.GROUPS for cpu in trial.CPUS]
        with patch.object(trial, "captures", return_value=readings), \
                patch.object(phase_summary, "studies", return_value=(direct, registered)) as selected, \
                patch.object(trial, "compare", side_effect=lambda batch, runs, source: source["prefix"]):
            result = trial.score(all_groups=True)
            selected.assert_called_once_with(phase_replay.WRITEBACK)
            self.assertEqual(result["candidate"], trial.replay.trial.WRITEBACK)
            self.assertEqual(result["receipts"], 4 * len(trial.GROUPS))
            self.assertEqual(result["batches"], {b.prefix: b.prefix for b in registered.values()})
            direct["sequences"]["candidate"] = trial.replay.trial.FEEDBACK
            with self.assertRaisesRegex(Invalid, "mixed"):
                trial.score(all_groups=True)

    def test_single_packet_set_and_opposite_order(self):
        first, second = [trial.schedule(cpu) for cpu in trial.CPUS]
        self.assertEqual(len(first), 312)
        self.assertEqual(second, first[156:] + first[:156])
        self.assertEqual(second, list(trial.pairs(first, True)))
        self.assertEqual(Counter(s["packet"] for s in first), Counter({s["packet"]: 2 for s in first}))
        self.assertEqual(len({s["case"] for s in first}), 156)
        self.assertEqual({s["language"] for s in first}, {"CPP20", "RUST2024"})
        for cpu in (1, False, 0.0):
            with self.assertRaises(Invalid):
                trial.schedule(cpu)
        with self.assertRaises(ValueError):
            list(trial.pairs([1, 2, 3], True))

    def test_checked_distinct_receipts_only(self):
        archive = trial.worker_replay
        capture, repeat = [trial.revision.read(p) for p in (archive.ARCHIVE, archive.REPEATS[0])]
        cpu = capture["meta"]["cpu"]
        first = capture["rows"][0]
        s = dict(case="sample", packet=first["request_sha256"], expected_sha256=first["stdout_sha256"])
        sample = dict(meta=capture["meta"], rows=[first, repeat["rows"][0]])
        with patch.object(trial, "schedule", return_value=[s, s]):
            seen = set()
            runs = trial.checked(sample, cpu, seen)
            self.assertEqual(len(seen), 2)
            self.assertEqual(len(runs["sample"]), 2)
            self.assertGreater(runs["sample"][0]["estimated_cpu_ns"], 0)
            with self.assertRaisesRegex(Invalid, "reused"):
                trial.checked(sample, cpu, seen)
            with self.assertRaisesRegex(Invalid, "CPU"):
                trial.checked(sample, cpu + 1, set())
            for change in (lambda r: r.update(request_sha256="0" * 64),
                           lambda r: r.update(stdout_sha256="0" * 64),
                           lambda r: r.update(sse_sha256=first["sse_sha256"]),
                           lambda r: r["result"].update(status="Wrong Answer"),
                           lambda r: r["result"].update(exit_code=1),
                           lambda r: r["result"].update(stdout_truncated=True),
                           lambda r: r["result"].update(work_measurement_execution={}),
                           lambda r: r["result"]["work_measurement"]["installation"].update(
                               client_sha256=trial.replay.trial.FEEDBACK)):
                invalid = deepcopy(sample)
                change(invalid["rows"][1])
                with self.subTest(change=change), self.assertRaises(Invalid):
                    trial.checked(invalid, cpu, set())

            def read(c, group):
                data = deepcopy(sample)
                data["meta"]["cpu"] = c
                if c == trial.CPUS[1]:
                    for i, row in enumerate(data["rows"]):
                        row["sse_sha256"] = str(i) * 64
                return data

            # The first CPU's streams reappear only in the next group.
            with patch.object(trial, "read", read):
                captures = trial.captures(all_groups=True)
                self.assertEqual([next(captures)[0] for _ in trial.CPUS], list(trial.CPUS))
                with self.assertRaisesRegex(Invalid, "reused"):
                    next(captures)

    def test_all_reports_and_limits(self):
        output = StringIO()
        trial.reports(output)
        reports = [json.loads(line) for line in output.getvalue().splitlines()]
        expected = [row["result"]["work_measurement"] for c in trial.CPUS for row in trial.read(c)["rows"]]
        self.assertEqual(len(reports), 624)
        self.assertEqual(reports, expected)
        results = trial.score()
        self.assertEqual(results["receipts"], 624)
        self.assertNotEqual(results["installed"], results["candidate"])
        for batch, n, same, clear, close, ratios, matches, winners in (
                ("sequences", 96, 94, 10, 28, 29, 708, 0),
                ("sustained", 36, 36, 15, 3, 12, 268, 6),
                ("complexity", 24, 24, 12, 1, 8, 181, 10)):
            item = results["batches"][batch]
            self.assertEqual((item["cases"], item["receipts"], item["stable_1pct"]), (n, 4*n, same))
            self.assertEqual((item["completed"], item["excluded"]), (n, []))
            methods = item["clocks"]["methods"]
            self.assertEqual((methods["agreed_125"]["n"], methods["agreed_125"]["installed"]["both"]),
                             (clear, clear))
            self.assertEqual(methods["installed"]["worse_of_two"]["within"]["130"], ratios)
            self.assertEqual(item["clocks"]["absolute"]["installed"]["within"]["130"], close)
            decisions = item["decisions"]["installed"]
            self.assertEqual(decisions["prediction_flips"], 0)
            for arm in ("forward", "reverse"):
                self.assertEqual(decisions["held_out"][arm]["correct"], matches)
                self.assertEqual(decisions["winners"][arm]["correct"], winners)

    def test_all_registered_worker_batches(self):
        result = trial.score(all_groups=True)
        self.assertEqual(result["candidate"], trial.replay.trial.WRITEBACK)
        self.assertEqual(result["receipts"], 6640)
        groups = result["batches"]
        self.assertEqual(len(groups), 24)
        self.assertEqual(sum(g["completed"] for g in groups.values()), 1660)
        self.assertEqual(sum(g["stable_1pct"] for g in groups.values()), 1609)
        self.assertEqual(groups["transfers"]["receipts"], 192)
        self.assertEqual(groups["arrays"]["receipts"], 160)
        self.assertEqual(groups["records"]["receipts"], 96)
        self.assertEqual(groups["routes"]["receipts"], 192)
        self.assertEqual(groups["queries"]["receipts"], 192)
        self.assertEqual(groups["lineage"]["receipts"], 96)
        for group in ("strings", "searches", "workloads", "scans", "structures", "grids", "arrangements"):
            self.assertEqual(groups[group]["receipts"], 192)
        self.assertEqual(groups["challenges"]["receipts"], 384)
        installed = [g["decisions"]["installed"] for g in groups.values()]
        self.assertEqual(sum(i["prediction_flips"] for i in installed), 1)
        self.assertEqual(sum(i["winners"]["n"] for i in installed), 385)
        for direction in ("forward", "reverse"):
            self.assertEqual(sum(i["winners"][direction]["correct"] for i in installed), 168)
            held = [i["held_out"][direction] for i in installed]
            self.assertEqual(tuple(sum(x[k] for x in held)
                                   for k in ("n", "correct", "missed_timeouts", "false_timeouts")),
                             (12894, 12223, 640, 31))

        for clock, expected in (("worker", (1347, 6706, 1344, 1238, 1215, 796)),
                                ("installed", (15, 15, 1, 0, 0, 0)),
                                ("base", (16, 16, 4, 0, 0, 0)),
                                ("plus", (17, 17, 5, 0, 0, 0))):
            repeats = [g["repeat_limits"][clock] for g in groups.values()]
            self.assertEqual(sum(row["cases"] for row in repeats), 1660)
            fields = ("affected", "case_limits", "either_1pct", "both_1pct", "either_5pct", "both_5pct")
            self.assertEqual(tuple(sum(row[k] for row in repeats) for k in fields), expected, clock)

        submissions = trial.trial_submissions.summarize(result)
        self.assertEqual(tuple(submissions[k] for k in ("problems", "grids", "stable", "separated")),
                         (55, 440, 391, 71))
        coverage = submissions["input_coverage"].values()
        self.assertEqual(tuple(sum(r[k] for r in coverage) for k in ("eligible", "registered")), (415, 443))
        for reading in ("plus_cpu0", "plus_cpu2"):
            s = submissions["readings"][reading]
            self.assertEqual(tuple(s[k] for k in ("n", "correct", "all_four", "separated")),
                             (1698, 1610, 344, 41))
        methods = trial.trial_gaps.summarize(result)["axes"]["methods"]
        self.assertEqual((methods["n"], methods["close"], methods["overstatement"]["plus"]), (830, 100, 11))
        for cutoff, n, ordered, separated, reversed_count in (
                ("110", 569, 541, 508, 17), ("125", 446, 438, 400, 2)):
            group = methods["minimum"][cutoff]
            self.assertEqual(group["n"], n)
            self.assertEqual(group["plus"], dict(ordered=ordered, separated=separated, reversed=reversed_count))
