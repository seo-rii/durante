"""Score native outcomes only against their completed Durante replays."""
import json
import unittest

from experiments.locality import default_model as m, observations
from experiments.locality.test_default_model import forwarded


def line(row):
    return json.dumps(row).encode() + b"\n"


class Observations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = m.read_model()
        cls.report = forwarded(model["engine"])
        prediction = m.predict(cls.report, model)
        cls.ns = prediction["estimated_cpu_ns"]
        cls.limit = prediction["estimated_cpu_ms_ceil"]

    def row(self, ns, status="Accepted", source="wait_rusage"):
        timeout = status == "Time Limit Exceeded"
        block = dict(version=1, authority="diagnostic_only", state="complete", report=self.report,
                     output_check="expected_output" if timeout else "native_output")
        row = dict(status=status, cpu_time_ns=ns, cpu_time_ms=(ns + 999_999) // 1_000_000,
                   cpu_accounting=dict(selected_source=source,
                                       process_clock_peak_ns=ns if source == "process_clock" else 0,
                                       wait_user_ns=ns, wait_system_ns=0, rusage_baseline_ns=0,
                                       wait_target_ns=ns if source == "wait_rusage" else 0),
                   work_measurement_observation=block)
        if timeout:
            row["verdict_source"] = {"wait_rusage": "cpu_time_final", "process_clock": "cpu_time",
                                     "cgroup": "cpu_time_cgroup_final"}[source]
        else:
            row.update(exit_code=0, verdict_source="stdout")
        return row

    def test_duration_errors_exclude_censored_timeouts(self):
        rows = [self.row(self.ns), self.row(2 * self.ns, "Wrong Answer"),
                self.row(2 * self.ns, source="process_clock"), self.row(8 * self.ns),
                self.row(8 * self.ns, "Wrong Answer"), self.row(100 * self.ns, "Time Limit Exceeded")]
        result = observations.summarize(map(line, rows))
        self.assertEqual((result["n"], result["cpu_timeouts"]), (6, 1))
        completed = result["completed"]
        self.assertEqual(completed["n"], 5)
        self.assertEqual((completed["median_pct"], completed["p95_pct"]), (50, 87.5))
        self.assertEqual(completed["within_30pct"], 1)
        self.assertEqual(completed["within_30pct_or_10ms"], sum(
            abs(self.ns - r["cpu_time_ns"]) <= max(10_000_000, 0.3 * r["cpu_time_ns"]) for r in rows[:-1]))
        self.assertEqual(result["deadlines"]["n"], 0)

    def test_strict_and_long_timing_counts_exclude_timeouts(self):
        # Keep estimates fixed to exercise equality at each relative error boundary.
        from unittest.mock import patch

        samples = [(5_000_000, 10_000_000), (10_000_000, 0), (99_999_999, 99_999_999),
                   (100_000_000, 120_000_000), (100_000_000, 69_999_999), (100_000_000, 70_000_000)]
        rows = [self.row(actual) for actual, _ in samples]
        rows.append(self.row(200_000_000, "Time Limit Exceeded", "process_clock"))
        guesses = [dict(estimated_cpu_ns=estimate) for _, estimate in samples] + [{}]
        with patch.object(m, "_predict", side_effect=guesses):
            done = observations.summarize(map(line, rows))["completed"]
        self.assertEqual(done["n"], 6)
        self.assertEqual(done["within_20pct"], 2)
        self.assertEqual(done["within_30pct"], 3)
        self.assertEqual(done["within_30pct_or_10ms"], 5)
        self.assertEqual(done["within_10pct_or_5ms"], 2)
        self.assertEqual(done["zero_within_10ms"], 2)
        self.assertEqual(done["at_least_100ms"], dict(n=3, within_30pct=2))

    def test_deadlines_only_use_an_explicit_limit_on_that_row(self):
        done = self.row(1, "Wrong Answer")
        stopped = self.row(((self.ns * 3 + 999) // 1000) * 1000, "Time Limit Exceeded", "cgroup")
        rows = [dict(done, limit_ms=self.limit - 1), dict(done, time_ms=1, wall_time_ms=1),
                dict(stopped, limit_ms=self.limit), dict(stopped, limit_ms=self.limit - 1),
                dict(stopped, time_ms=100, wall_time_ms=100), dict(done, limit_ms=self.limit)]
        result = observations.summarize(map(line, rows))
        counts = result["deadlines"]
        self.assertEqual((counts["n"], counts["false_pass"], counts["false_timeout"]), (4, 1, 1))
        totals = result["deadlines_by_development_band"]
        for key in counts:
            self.assertEqual(totals["one_side"][key] + totals["straddles"][key], counts[key])
            self.assertEqual(sum(c[key] for c in result["distance_to_limit_pct"].values()), counts[key])

    def test_timeouts_alone_have_no_completion_statistics(self):
        stopped = self.row(self.ns * 2, "Time Limit Exceeded")
        result = observations.summarize([line(stopped)])
        self.assertEqual(result["cpu_timeouts"], 1)
        self.assertEqual(result["completed"]["n"], 0)
        self.assertIsNone(result["completed"]["median_pct"])
        self.assertIsNone(result["completed"]["p95_pct"])

    def test_request_deadline_is_checked_against_the_final_cpu_measurement(self):
        result = observations.summarize([line(dict(self.row(1_000_000), limit_ms=1))])
        self.assertEqual(result["completed"]["p95_pct"], result["completed"]["median_pct"])
        for row in (self.row(1_000_001), self.row(1_000_000, "Time Limit Exceeded", "cgroup")):
            with self.assertRaisesRegex(ValueError, "request limit"):
                observations.summarize([line(dict(row, limit_ms=1))])

        for source in ("cpu_time", "cpu_time_cgroup", "cpu_time_final", "cpu_time_cgroup_final"):
            account = {"cpu_time": "process_clock", "cpu_time_final": "wait_rusage"}.get(source, "cgroup")
            def stopped(ns):
                return line(dict(self.row(ns, "Time Limit Exceeded", account), limit_ms=1, verdict_source=source))
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "request limit"):
                    observations.summarize([stopped(1_000_000)])
                over = 1_001_000 if account == "cgroup" else 1_000_001
                self.assertEqual(observations.summarize([stopped(over)])["cpu_timeouts"], 1)

    def test_deadline_evidence_distinguishes_poll_and_final_accounting(self):
        stopped = dict(self.row(2_001_000, "Time Limit Exceeded", "wait_rusage"), limit_ms=2,
                       verdict_source="cpu_time")
        # A final wait may exceed the deadline even if no poll did.
        final = dict(stopped, verdict_source="cpu_time_final")
        self.assertEqual(observations.summarize([line(final)])["cpu_timeouts"], 1)
        for peak in (0, 2_000_000):
            stopped["cpu_accounting"]["process_clock_peak_ns"] = peak
            with self.subTest(peak=peak), self.assertRaises(ValueError):
                observations.summarize([line(stopped)])
        stopped["cpu_accounting"]["process_clock_peak_ns"] = 2_000_001
        self.assertEqual(observations.summarize([line(stopped)])["cpu_sources"], {"wait_rusage": 1})
        with self.assertRaises(ValueError):
            observations.summarize([line(final)])
        poll = self.row(2_001_000, "Time Limit Exceeded", "process_clock")
        for source in ("cpu_time_final", "cpu_time_cgroup_final"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                observations.summarize([line(dict(poll, verdict_source=source))])
        group = dict(self.row(2_002_000, "Time Limit Exceeded", "cgroup"), limit_ms=2)
        group["cpu_accounting"]["process_clock_peak_ns"] = 2_000_001
        live = dict(group, verdict_source="cpu_time")
        self.assertEqual(observations.summarize([line(live)])["cpu_sources"], {"cgroup": 1})
        for invalid in (dict(group, verdict_source="cpu_time_final"),
                        dict(poll, cpu_time_ns=2_000_999, verdict_source="cpu_time_cgroup", limit_ms=2,
                             cpu_accounting=dict(poll["cpu_accounting"], process_clock_peak_ns=2_000_999)),
                        dict(group, cpu_time_ns=2_001_999), self.row(1001, source="cgroup")):
            with self.subTest(source=invalid["verdict_source"]), self.assertRaises(ValueError):
                observations.summarize([line(invalid)])

    def test_unannotated_timeout_still_requires_a_possible_native_limit(self):
        for reason, winner, ns, peak in (
                ("cpu_time", "wait_rusage", 2_000_000, 1_000_000),
                ("cpu_time_cgroup", "process_clock", 1_000_999, 1_000_999),
                ("cpu_time_final", "wait_rusage", 2_000_000, 1_000_001),
                ("cpu_time_cgroup_final", "cgroup", 2_000_000, 1_000_001)):
            row = dict(self.row(ns, "Time Limit Exceeded", winner), verdict_source=reason)
            row["cpu_accounting"]["process_clock_peak_ns"] = peak
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                observations.summarize([line(row)])
        for winner, ns in (("wait_rusage", 2_000_001), ("cgroup", 2_001_000)):
            row = self.row(ns, "Time Limit Exceeded", winner)
            row["cpu_accounting"]["process_clock_peak_ns"] = 2_000_000
            result = observations.summarize([line(row)])
            self.assertEqual((result["cpu_timeouts"], result["deadlines"]["n"]), (1, 0))

    def test_native_limits_respect_the_worker_range_including_unlabeled_results(self):
        last = 600_000
        edge = last * 1_000_000
        finished = self.row(edge)
        stopped = self.row(edge + 1_000, "Time Limit Exceeded")
        stopped["cpu_accounting"]["process_clock_peak_ns"] = edge
        result = observations.summarize(map(line, (finished, stopped, dict(finished, limit_ms=last),
                                                  dict(stopped, limit_ms=last))))
        self.assertEqual((result["cpu_timeouts"], result["deadlines"]["n"]), (2, 2))
        for status in ("Accepted", "Wrong Answer"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                observations.summarize([line(self.row(edge + 1, status))])
        for row in (finished, self.row(edge + 2_000_000, "Time Limit Exceeded")):
            with self.subTest(status=row["status"]), self.assertRaises(ValueError):
                observations.summarize([line(dict(row, limit_ms=last + 1))])
        for winner in ("cgroup", "wait_rusage"):
            row = self.row(edge + 2_000_000, "Time Limit Exceeded", winner)
            row["cpu_accounting"]["process_clock_peak_ns"] = edge + 1
            with self.subTest(winner=winner), self.assertRaises(ValueError):
                observations.summarize([line(row)])
        # A live stop need not have any prior poll that fits the upper limit.
        live = self.row(edge + 1, "Time Limit Exceeded", "process_clock")
        self.assertEqual(observations.summarize([line(live)])["cpu_timeouts"], 1)
        # The offline estimator can still ask about a hypothetical larger limit.
        self.assertFalse(m.predict(self.report, m.read_model(), limit_ms=last + 1)["simulated_over_limit"])

    def test_baseline_components_and_process_milliseconds_match_raw_wait(self):
        for source in ("wait_rusage", "process_clock", "cgroup"):
            row = dict(self.row(2_999_000, source=source), process_cpu_time_ms=3)
            account = row["cpu_accounting"]
            account.update(wait_user_ns=2_999_000, wait_system_ns=20_000, rusage_baseline_ns=20_000)
            # The earlier ready message included only the total. Later workers
            # send both components, including an explicit zero.
            old = line(row)
            account.update(rusage_baseline_user_ns=0, rusage_baseline_system_ns=20_000)
            self.assertEqual(observations.summarize([old, line(row)])["n"], 2)
            changes = (dict(account, rusage_baseline_system_ns=19_999),
                       dict(account, rusage_baseline_user_ns=True, rusage_baseline_system_ns=19_999),
                       {k: v for k, v in account.items() if k != "rusage_baseline_user_ns"},
                       {k: v for k, v in account.items() if k != "rusage_baseline_system_ns"})
            for bad in changes:
                with self.subTest(source=source, bad=bad), self.assertRaisesRegex(ValueError, "line 2:"):
                    observations.summarize([old, line(dict(row, cpu_accounting=bad))])
            for bad in (2, 4, True, 3.0):
                with self.subTest(source=source, bad=bad), self.assertRaises(ValueError):
                    observations.summarize([line(dict(row, process_cpu_time_ms=bad))])

    def test_selected_cpu_source_must_explain_the_reported_time(self):
        for source, peak, wait in (("process_clock", 99, 100), ("process_clock", 100, 101),
                                   ("wait_rusage", 100, 100), ("wait_rusage", 1, 99),
                                   ("cgroup", 99, 1), ("cgroup", 100, 0)):
            row = self.row(100, source=source)
            row["cpu_accounting"].update(process_clock_peak_ns=peak, wait_target_ns=wait)
            with self.subTest(source=source, peak=peak, wait=wait), self.assertRaisesRegex(ValueError, "source"):
                observations.summarize([line(row)])
        row = self.row(100, source="process_clock")
        row["cpu_accounting"]["wait_target_ns"] = 100
        self.assertEqual(observations.summarize([line(row)])["cpu_sources"], {"process_clock": 1})
        del row["cpu_accounting"]["wait_target_ns"]
        with self.assertRaises(ValueError):
            observations.summarize([line(row)])
        for field in ("started_participants", "communication_cpu_by_role"):
            with self.assertRaises(ValueError):
                observations.summarize([line(self.row(100) | {field: {}})])

    def test_wait_time_subtracts_the_helper_baseline(self):
        row = self.row(100)
        account = row["cpu_accounting"]
        # A zero total is explicit even when the optional split is omitted.
        self.assertEqual(observations.summarize([line(row)])["completed"]["n"], 1)
        missing = {k: account[k] for k in ("selected_source", "process_clock_peak_ns", "wait_target_ns")}
        with self.assertRaises(ValueError):
            observations.summarize([line(dict(row, cpu_accounting=missing))])
        account.update(wait_user_ns=93, wait_system_ns=27, rusage_baseline_ns=20)
        self.assertEqual(observations.summarize([line(row)])["completed"]["n"], 1)
        for key in ("wait_user_ns", "wait_system_ns", "rusage_baseline_ns"):
            for bad in (dict(account, **{key: account[key] - 1}), dict(account, **{key: True}),
                        {k: v for k, v in account.items() if k != key}):
                with self.subTest(field=key, bad=bad), self.assertRaisesRegex(ValueError, "line 2:"):
                    observations.summarize([line(row), line(dict(row, cpu_accounting=bad))])
        # A poll can win a tie, but any positive final wait is still checkable.
        account.update(selected_source="process_clock", process_clock_peak_ns=100)
        self.assertEqual(observations.summarize([line(row)])["cpu_sources"], {"process_clock": 1})
        account["wait_user_ns"] -= 1
        with self.assertRaises(ValueError):
            observations.summarize([line(row)])

    def test_cgroup_timeout_cannot_have_a_wait_target(self):
        for source in ("cpu_time_cgroup", "cpu_time_cgroup_final"):
            for selected in ("wait_rusage", "process_clock"):
                row = dict(self.row(1_001_000, "Time Limit Exceeded", selected), verdict_source=source)
                row["cpu_accounting"]["wait_target_ns"] = 1_001_000
                with self.subTest(source=source, selected=selected), self.assertRaises(ValueError):
                    observations.summarize([line(row)])
            # The process clock may catch up after the cgroup stop. The
            # worker records wait usage but leaves wait_target_ns at zero.
            winners = ("process_clock", "cgroup") if source == "cpu_time_cgroup" else ("cgroup",)
            for selected in winners:
                row = dict(self.row(1_001_000, "Time Limit Exceeded", selected), verdict_source=source)
                row["cpu_accounting"].update(wait_user_ns=70, wait_system_ns=40, rusage_baseline_ns=5)
                self.assertEqual(observations.summarize([line(row)])["cpu_sources"], {selected: 1})
        # The live process clock can trigger the kill before final wait4 wins.
        row = dict(self.row(1_001_000, "Time Limit Exceeded", "wait_rusage"), verdict_source="cpu_time")
        row["cpu_accounting"].update(process_clock_peak_ns=1_000_001, wait_user_ns=1_000_000,
                                     wait_system_ns=2_000, rusage_baseline_ns=1_000)
        self.assertEqual(observations.summarize([line(row)])["cpu_timeouts"], 1)

    def test_language_annotation_is_explicit_and_optional(self):
        row = self.row(100)
        language = {"cpp": "CPP20", "native": "RUST2024"}[self.report["family"]]
        block = dict(row["work_measurement_observation"], report=dict(self.report, lang=language))
        result = observations.summarize([line(row), line(dict(row, lang=language)),
                                         line(dict(row, language=language)),
                                         line(dict(row, work_measurement_observation=block)),
                                         line(dict(row, lang=" " + language.lower() + "\t",
                                                   work_measurement_observation=block))])
        self.assertEqual(result["languages"], {"unlabeled": 1, language: 4})

    def test_reject_the_entire_stream_at_the_offending_line(self):
        good = self.row(1_000_001)
        raw = line(good)
        for change in (dict(cpu_time_ns=0), dict(cpu_time_ns=True), dict(cpu_time_ms=1),
                       dict(raw_cpu_time_ns=1), dict(raw_cpu_time_ms=1), dict(cpu_time_sampling={"samples": []}),
                       dict(cpu_time_normalization={"scale_ppm": 900_000}), dict(steps=[good]),
                       dict(cpu_accounting={"selected_source": "wall_time"}), dict(cpu_accounting={}),
                       dict(limit_ms=0), dict(limit_ms=True), dict(limit_ms=1.5)):
            with self.subTest(change=list(change)), self.assertRaisesRegex(ValueError, "line 2:"):
                observations.summarize([raw, line(good | change)])
        direct = dict(good, work_measurement=self.report)
        del direct["work_measurement_observation"]
        wall = dict(self.row(self.ns, "Time Limit Exceeded"), verdict_source="wall_time")
        duplicate = raw[:-2] + b',"cpu_time_ms":2}\n'
        for invalid in (duplicate, line(wall), line(direct)):
            with self.assertRaisesRegex(ValueError, "line 2:"):
                observations.summarize([raw, invalid])
        with self.assertRaises(ValueError):
            observations.summarize(iter(()))
