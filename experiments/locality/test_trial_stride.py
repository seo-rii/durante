"""Check that both clients use the previous schedules, controls and native recordings."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, revision, trial_entry as entry, trial_stride_pairs as study,
               trial_stride_results as results, trial_terminal_pairs as previous,
               trial_terminal_results as terminal)
from .device_votes import AC, TLE
from collect import Invalid


class StrideComparison(TestCase):
    def test_history_and_native_cost_use_only_the_original_worker_schedules(self):
        with patch.object(results.trial_stride_history, "registrations") as plan, \
             patch.object(results.trial_saved_score, "score", return_value={}) as history, \
             patch.object(results.trial_native_cost, "score", return_value={}) as cost, \
             patch.object(results, "score", return_value={}) as recent, redirect_stdout(StringIO()):
            results.main([])
            plan.assert_not_called()
            results.main(["--history"])
            results.main(["--history-cost"])
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                results.main(["--history", "--history-cost"])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(plan.call_count, 2)
            history.assert_called_once_with(source=results.trial_stride_history)
            cost.assert_called_once_with(results.trial_stride_history)
            recent.assert_called_once_with()

    def test_only_the_clients_change_across_six_schedules_and_the_seventh_is_new(self):
        plan = study.registrations()
        self.assertEqual((plan["problems"], plan["cases"]), (14, 448))
        self.assertEqual(study.DEVELOPMENT, tuple(previous.PANELS))
        self.assertEqual(study.NEW, "depot-zone")
        self.assertEqual(plan["groups"].pop(study.NEW),
                         dict(previous_cases=384, cases=64, binaries=8, inputs=16))
        self.assertEqual(plan["groups"], previous.registrations()["groups"])
        self.assertEqual(study.fresh.registrations(),
                         dict(previous_cases=2946, cases=64, binaries=8, inputs=16))
        self.assertEqual(study.CLIENTS["base"], previous.CLIENTS["plus"])
        self.assertNotIn(study.CLIENTS["plus"], (*previous.CLIENTS.values(), model.R1_CLIENT))
        for key, old in previous.PANELS.items():
            panel = study.PANELS[key]
            self.assertEqual(panel, replace(old, clients=study.CLIENTS))
            self.assertEqual(panel.cpus, (4, 6))
            for cpu in panel.cpus:
                self.assertEqual(list(entry.schedule(study.cases(key), cpu, panel)),
                                 list(entry.schedule(previous.cases(key), cpu, old)))

    def test_reject_a_different_pair_or_schedule_before_reading(self):
        with self.assertRaisesRegex(Invalid, "schedules"):
            results.recordings(previous)
        key = "join-pairs"
        panel = study.PANELS[key]
        for bad in (previous.PANELS[key], replace(panel, cpus=(6, 4)), replace(panel, native_each_side=3),
                    replace(panel, registration=study.PANELS["price-flow"].registration)):
            source = SimpleNamespace(CLIENTS=study.CLIENTS, PANELS={**study.PANELS, key: bad})
            with self.assertRaisesRegex(Invalid, "schedules"):
                results.recordings(source)
        with self.assertRaises(Invalid):
            study.cases("unknown")

    def test_reader_binds_the_archive_to_the_group_and_cpu(self):
        key = "price-flow"
        sample = {"cpu": 6}
        pins = {key: {cpu: model.fingerprint({"cpu": cpu}) for cpu in (4, 6)}}
        with patch.object(study, "PINS", pins), patch.object(revision, "read", return_value=sample) as read:
            self.assertEqual(study.read(key, 6), sample)
            read.assert_called_once_with(model.HERE / "stride-access-price-flow-cpu6.json.gz")
            for bad, cpu in ((key, 4), (key, 6.0), (key, 2), ("unknown", 6)):
                with self.assertRaises(Invalid):
                    study.read(bad, cpu)

    def test_each_direct_launch_has_one_client_schedule_and_a_distinct_capture(self):
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        frozen = model.read_model()
        seen, hosts = set(), set()
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            for cpu in panel.cpus:
                data = study.read(key, cpu)
                groups, reports = entry.checked_run(data, cpu, study.cases(key), frozen, panel)
                self.assertEqual((len(groups), len(reports), len(data["rows"])), (64, 256, 768))
                seen.update(model.fingerprint(row) for row in data["rows"])
                hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
        self.assertEqual((len(seen), len(hosts)), (10_752, 1))
        with patch.object(revision, "read", return_value=study.read("price-flow", 4)):
            with self.assertRaises(Invalid):
                previous.read("price-flow", 4)
            with self.assertRaises(Invalid):
                study.read(study.NEW, 4)

    def test_both_native_grids_are_required_for_all_seven_groups(self):
        meta = dict(problems=14, cases=448, unique_streams=71_680)
        self.assertEqual(results.WINDOWS[:-1], terminal.WINDOWS)
        self.assertEqual(results.WINDOWS[-1][0].BATCHES, (study.fresh.BATCH,))
        with patch.object(results.ready, "collect", return_value=(meta, {})) as collect:
            self.assertEqual(results.recordings(), (meta, {}))
            collect.assert_called_once_with(study, study.REGISTRATIONS, results.WINDOWS)
            for key in meta:
                collect.return_value = ({**meta, key: meta[key] - 1}, {})
                with self.assertRaisesRegex(Invalid, "coverage"):
                    results.recordings()

    def test_new_only_loads_both_native_grids_for_the_held_out_pair(self):
        meta = dict(problems=2, cases=64, unique_streams=10_240)
        with patch.object(results.ready, "collect", return_value=(meta, {})) as collect:
            with self.assertRaises(Invalid):
                results.recordings(new_only=1)
            self.assertEqual(results.recordings(new_only=True), (meta, {}))
            collect.assert_called_once_with(study, {study.NEW: study.fresh}, results.WINDOWS[-1:])
            with self.assertRaisesRegex(Invalid, "coverage"):
                results.recordings()
            collect.return_value = (dict(meta, unique_streams=10_239), {})
            with self.assertRaisesRegex(Invalid, "coverage"):
                results.recordings(new_only=True)

    def test_pooled_results_use_all_eight_votes_per_input_and_four_aligned_runs(self):
        meta, panels = results.recordings()
        report = terminal.evaluate(study, meta, panels, plan=study)
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(meta["unique_streams"], 71_680)
        for grid, (first, (second, _)) in panels.items():
            original = report["overall"]["grids"][grid]
            rows = {(r["program"], r["ms"]): r for r in original["rows"]}
            self.assertEqual(len(rows), 56 * len(meta["deadlines_ms"][grid]))
            builds = {}
            for name in first["native"]:
                program = "/".join(name.split("/", 2)[:2])
                builds.setdefault(program, []).append(name)
            for (program, ms), row in rows.items():
                votes = [[vote for batch in (first["votes"], second)
                          for runs in batch[name, ms].values() for vote in runs[1:]]
                         for name in builds[program]]
                self.assertTrue(all(len(v) == 8 for v in votes))
                expected = TLE if [TLE] * 8 in votes else AC if all(v == [AC] * 8 for v in votes) else None
                self.assertEqual(row["pooled"], expected)
                for arm, readings in first["readings"].items():
                    peaks = [max(readings[name][i] for name in builds[program]) for i in range(4)]
                    self.assertEqual(row["peaks_ns"][arm], peaks)
        for key, counts in (("previous", (535, 41, 123, 79, 61)), ("new", (94, 2, 24, 17, 13)),
                            ("overall", (629, 43, 147, 96, 74))):
            limits = report[key]["combined_limits"]
            self.assertEqual((limits["plus"]["settled"], limits["plus"]["excluded"],
                              *(limits[k]["current_errors"] for k in ("installed", "base", "plus"))), counts)

    def test_a_correction_does_not_hide_a_regression_or_a_split_reference(self):
        names = [f"p{i}/build{b}/{j}" for i in range(14) for b in range(4) for j in range(8)]
        batches = {k: names[i*64:(i+1)*64] for i, k in enumerate(study.PANELS)}
        source = SimpleNamespace(PANELS=study.PANELS, cases=lambda k: [dict(name=n) for n in batches[k]])
        late, early = names[0], batches[study.NEW][8]
        base = {n: [12_000_000] * 4 for n in names}
        plus = {**base, late: [16_000_001] * 4, early: [16_000_001] * 4}
        readings = dict(installed=base, base=base, plus=plus)
        times = {arm: dict.fromkeys(names, ns) for arm, ns in (("base", 1000), ("plus", 1100))}
        passed, failed = ({cpu: [AC, vote, vote] for cpu in ("cpu0", "cpu2")} for vote in (AC, TLE))
        panels = {}
        for key, limits in (("original", results.ready.LIMITS), ("windows", results.ready.windows.LIMITS)):
            votes = {(n, ms): failed if ms < 12 or n == late and ms <= 16 else passed
                     for n in names for ms in limits}
            again = votes.copy()
            if key == "windows":
                again[early, 12] = failed
            panels[key] = dict(native=base, votes=votes, readings=readings, times=times), (again, base)

        def controls(_, schedules):
            subset = [n for k in schedules for n in batches[k]]
            totals = {k: dict(cpu_ns=sum(t[n] for n in subset)) for k, t in times.items()}
            return dict(overall=dict(cases=len(subset), clients=totals), without_controls={},
                        schedules={k: dict(cases=64) for k in schedules})

        meta = dict(problems=14, cases=len(names))
        with patch.object(terminal.trial_native_cost, "compare", side_effect=controls):
            split = terminal.evaluate(source, meta, panels, plan=study)
        report = split["overall"]
        self.assertEqual([r["case"] for r in split["new"]["differences"]], [early])
        self.assertEqual([r["case"] for r in split["previous"]["differences"]], [late])
        incomplete = controls(source, study.PANELS)
        del incomplete["schedules"][study.NEW]
        with patch.object(terminal.trial_native_cost, "compare", return_value=incomplete):
            with self.assertRaisesRegex(Invalid, "controls"):
                terminal.evaluate(source, meta, panels, plan=study)
        self.assertEqual(report["direct_stability"]["ratio"], 1.1)
        self.assertEqual([row["case"] for row in report["differences"]], [late, early])
        for key in panels:
            changes = report["grids"][key]["changes"]["base"]
            self.assertEqual(changes["corrected_timeouts"][0]["matching_inputs"], [late])
            self.assertEqual([r["case"] for r in changes["submissions"]["regressed"]],
                             ["p12/build1"] if key == "original" else [])
        bound = report["combined_limits"]["plus"]
        self.assertEqual((bound["settled"], bound["excluded"], bound["current_errors"]), (671, 1, 1))
