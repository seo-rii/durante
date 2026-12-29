"""Check that the offline operand view preserves the evidence in each direct study."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, operand_view as view, phase_summary, trial_compute_pairs,
               trial_judge_grid, trial_limits, trial_operand_score, trial_saved_update, trial_v15r1 as worker)
from .device_votes import AC, TLE
from collect import Invalid


class OperandView(TestCase):
    def setUp(self):
        a, b = self.names = ("drift/gcc-diagonal/1024/local", "drift/gcc-diagonal/1024/random")
        good = dict(cpu2=[AC, AC, AC], cpu0=[TLE, AC, AC])
        split = dict(cpu2=[AC, AC, TLE], cpu0=[TLE, AC, AC])
        late = dict(cpu2=[TLE, TLE, TLE], cpu0=[AC, TLE, TLE])
        votes = {(name, ms): good for name in self.names for ms in view.LIMITS}
        votes[a, 2] = votes[a, 4] = split
        votes[b, 2] = late
        self.data = dict(votes=votes, native={name: [1, 2, 3, 4] for name in self.names},
                         readings={k: {a: [5, 6, 7, 8], b: [8, 7, 6, 5]} for k in view.CLIENTS},
                         times={k: {a: i, b: i + 10} for i, k in enumerate(view.CLIENTS, 1)})

    def rows(self):
        return list(view.programs("operands", set(self.names), self.data))

    def test_baselines_split_votes_and_decisive_timeout_on_another_input(self):
        program, = self.rows()
        self.assertEqual(program["actual"], [TLE, None] + [AC] * 6)
        local, random = program["inputs"]
        self.assertEqual(local, dict(sample="1024/local", native=[1, 2, 3, 4], installed=[5, 6, 7, 8],
                                     base=[5, 6, 7, 8], plus=[5, 6, 7, 8], cost=dict(installed=1, base=2, plus=3),
                                     votes=["100001"] * 2 + ["100000"] * 6, actual=[None] * 2 + [AC] * 6))
        self.assertEqual(random["votes"][0], "011111")
        self.assertEqual(random["actual"], [TLE] + [AC] * 7)

    def test_pool_each_input_before_deciding_the_submission(self):
        a, b = self.names
        votes = dict(self.data["votes"])
        # Only b timed out in the original. This time only a times out.
        votes[a, 2], votes[b, 2] = votes[b, 2], votes[b, 8]
        votes[a, 4] = votes[a, 8]
        controls = {a: [7, 8, 9, 10], b: [17, 18, 19, 20]}
        p, = view.programs("reuse", set(self.names), self.data, repeat=(votes, controls))
        self.assertEqual(p["actual"], [TLE, None] + [AC] * 6)
        self.assertEqual(p["repeat"]["actual"], [TLE] + [AC] * 7)
        self.assertEqual(p["repeat"]["pooled"], [None, None] + [AC] * 6)
        left, right = p["inputs"]
        self.assertEqual(left["repeat"]["native"], controls[a])
        self.assertEqual(left["repeat"]["votes"][0], "011111")
        self.assertEqual(right["repeat"]["actual"], [AC] * 8)
        self.assertIsNone(right["repeat"]["pooled"][0])
        votes[b, 2] = self.data["votes"][b, 2]
        p, = view.programs("reuse", set(self.names), self.data, repeat=(votes, controls))
        self.assertEqual(p["repeat"]["pooled"][0], TLE)
        self.assertEqual(p["inputs"][1]["repeat"]["pooled"][0], TLE)

    def test_repeat_must_cover_the_same_inputs_and_keep_exact_times(self):
        names = set(self.names)
        bad = dict(self.data["native"])
        bad[self.names[0]] = [2**53, 1, 2, 3]
        for repeat in ((self.data["votes"], bad), ({}, self.data["native"]), (self.data["votes"], {})):
            with self.subTest(repeat=repeat), self.assertRaises(Invalid):
                list(view.programs("reuse", names, self.data, repeat=repeat))
        with self.assertRaisesRegex(Invalid, "one comparison"):
            view.html(compute=True, saved=True)

    def test_censored_controls_keep_positions_and_all_votes_on_both_grids(self):
        a, b = self.names
        controls = {a: [5, 6, 7, 8], b: [9, 10, 11, 12]}
        repeat = self.data["votes"], controls
        for group in ("owner-span", "owner-span-windows", "ids-steps", "ids-steps-windows",
                      "join-pairs", "join-pairs-windows", "ready", "ready-windows", "all-ready",
                      "all-ready-windows", "price-flow", "price-flow-windows", "depot-zone", "depot-zone-windows"):
            with self.subTest(group=group):
                args = group, set(self.names), self.data
                expected, = view.programs(*args, repeat=repeat)
                original = [1, None, 3, 4]
                later = [9, 10, None, 12]
                expected["inputs"][0]["native"] = original
                expected["inputs"][1]["repeat"]["native"] = later
                with patch.dict(controls, {b: later}):
                    with self.assertRaisesRegex(Invalid, "duration"):
                        list(view.programs(*args, repeat=repeat))
                    with patch.dict(self.data["native"], {a: original}):
                        actual, = view.programs(*args, repeat=repeat, censored=True)
                        self.assertEqual(actual, expected)
                with patch.dict(self.data["native"], {a: original}), self.assertRaisesRegex(Invalid, "duration"):
                    list(view.programs(*args, repeat=repeat))

    def test_censoring_never_permits_missing_estimates_or_invalid_durations(self):
        name = self.names[0]
        names = set(self.names)
        for group in ("reuse", "links-grid", "routing-sum-windows"):
            with self.subTest(group=group), self.assertRaisesRegex(Invalid, "censored"):
                list(view.programs(group, names, self.data, censored=True))
        for arm in view.CLIENTS:
            with self.subTest(arm=arm), patch.dict(self.data["readings"][arm], {name: [1, None, 3, 4]}), \
                 self.assertRaisesRegex(Invalid, "duration"):
                list(view.programs("owner-span", names, self.data, censored=True))
        for bad in ([1, None, 3], [1, None, 0, 4], [1, None, True, 4], [1, None, 3, 2**53]):
            with self.subTest(bad=bad), patch.dict(self.data["native"], {name: bad}), \
                 self.assertRaisesRegex(Invalid, "duration"):
                list(view.programs("owner-span", names, self.data, censored=True))

    def test_reject_inexact_cost_partial_readings_and_bad_votes(self):
        name = self.names[0]
        for mapping, key, bad in ((self.data["times"]["base"], name, 2**53),
                                  (self.data["readings"]["plus"], name, [1, 2, 3]),
                                  (self.data["native"], name, [True] * 4),
                                  (self.data["votes"], (name, 2), dict(cpu0=[AC] * 3))):
            with patch.dict(mapping, {key: bad}), self.assertRaises(Invalid):
                self.rows()
        del self.data["votes"][name, 4]
        with self.assertRaisesRegex(Invalid, "grid"):
            self.rows()

    def test_reject_another_panel_before_rendering(self):
        groups = dict(operands={}, updates={}, keyslots={})
        wrong = {"updates": set(self.names)}, self.data, dict(clients=view.trial_operands.CLIENTS)
        with patch.object(view.candidate, "acquire", return_value=(groups, {}, {})), \
             patch.object(view.study, "collect", return_value=wrong), self.assertRaisesRegex(Invalid, "inputs"):
            view.payload()

    def test_payload_cannot_close_the_script(self):
        with patch.object(view, "payload", return_value=dict(value="관측</script><a>")):
            html = view.html()
        self.assertIn(r"관측\u003c/script>\u003ca>", html)
        self.assertNotIn("__PAYLOAD__", html)

    def test_registered_panels_match_scored_readings_costs_and_exclusions(self):
        payload, report = view.payload(), trial_operand_score.score()
        self.assertEqual(payload["authority"], "diagnostic_only")
        self.assertIs(payload["trusted_verdict_eligible"], False)
        self.assertEqual(payload["model_sha256"], report["model_sha256"])
        self.assertEqual(payload["limits"], [2, 4, 8, 16, 32, 64, 128, 256])
        self.assertEqual(len(payload["programs"]), 20)
        self.assertEqual(sum(len(p["inputs"]) for p in payload["programs"]), 168)
        for key, panel in report["panels"].items():
            programs = [p for p in payload["programs"] if p["group"] == key]
            cases = {f"{p['problem']}/{p['build']}/{r['sample']}": r for p in programs for r in p["inputs"]}
            self.assertEqual(payload["clients"], dict(installed=report["installed"], **panel["direct"]["clients"]))
            readings = {n: {k: r[k] for k in ("native", *view.CLIENTS)} for n, r in cases.items()}
            self.assertEqual(readings, panel["times_ns"])
            costs = {k: sum(r["cost"][k] for r in cases.values()) for k in view.CLIENTS}
            self.assertEqual(costs, panel["summary"]["cost"]["metered_cpu_ns"])
            for unit, rows in (("submissions", programs), ("input_limits", cases.values())):
                self.assertEqual(sum(r["actual"].count(None) for r in rows), panel["summary"][unit]["excluded"])


class ComputeView(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = view.compute_payload()
        cls.programs = cls.payload["programs"]

    def test_clients_and_separate_transfer_cases(self):
        self.assertEqual(self.payload["authority"], "diagnostic_only")
        self.assertIs(self.payload["trusted_verdict_eligible"], False)
        self.assertEqual(self.payload["model_sha256"], model.FROZEN_SHA256)
        self.assertEqual(self.payload["clients"], dict(installed=model.R1_CLIENT, **trial_compute_pairs.CLIENTS))
        self.assertEqual(self.payload["fresh"], "compute")
        self.assertEqual(Counter(p["group"] for p in self.programs), {"earlier": 284, "compute": 8})
        self.assertEqual({p["build"].split("-", 1)[0] for p in self.programs}, {"clang", "gcc", "rust"})
        fresh = [p for p in self.programs if p["group"] == "compute"]
        self.assertEqual({p["problem"] for p in fresh}, {"ballots", "rectsum"})
        names = {f"{p['problem']}/{p['build']}/{r['sample']}" for p in fresh for r in p["inputs"]}
        self.assertEqual(len(names), 64)
        self.assertEqual(names, {s["name"] for s in trial_compute_pairs.cases("compute")})

    def test_only_registered_inputs_at_their_own_eight_deadlines(self):
        limits = [2**i for i in range(1, 12)]
        self.assertEqual(self.payload["limits"], limits)
        schedules = (*trial_judge_grid.SCHEDULES, worker.COMPUTE)
        batches = [*phase_summary.HISTORY.values(), *(worker.TRANSFERS[key] for _, key in schedules)]
        expected = {s["case"]: tuple(batch.deadlines) for batch in batches for s in trial_limits.registered(batch)}
        cases = {f"{p['problem']}/{p['build']}/{r['sample']}": tuple(p["limits"])
                 for p in self.programs for r in p["inputs"]}
        self.assertEqual(len({(p["problem"], p["build"]) for p in self.programs}), 292)
        self.assertEqual(sum(len(p["inputs"]) for p in self.programs), 2156)
        self.assertEqual(Counter(cases.values()), {tuple(limits[:8]): 1468, tuple(limits[-8:]): 688})
        self.assertEqual(cases, expected)

    def test_held_out_votes_and_original_exclusions(self):
        verdicts = {"0000": AC, "1111": TLE}
        for program in self.programs:
            for row in program["inputs"]:
                self.assertEqual(len(row["votes"]), 8)
                self.assertTrue(all(len(v) == 6 and set(v) <= {"0", "1"} for v in row["votes"]))
                self.assertEqual(row["actual"], [verdicts.get(v[1:3] + v[4:]) for v in row["votes"]])
            columns = zip(*(row["actual"] for row in program["inputs"]), strict=True)
            actual = [TLE if TLE in c else None if None in c else AC for c in columns]
            self.assertEqual(program["actual"], actual)
        earlier = [p for p in self.programs if p["group"] == "earlier"]
        self.assertEqual(sum(p["actual"].count(None) for p in earlier), 86)
        self.assertEqual(sum(r["actual"].count(None) for p in earlier for r in p["inputs"]), 489)


class SavedView(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = view.compute_payload(saved=True)

    def test_overall_uses_each_original_limit_once_even_on_repeated_problems(self):
        errors = Counter()
        mixed = settled = 0
        for program in self.payload["programs"]:
            for limit, actual in zip(program["limits"], program["actual"], strict=True):
                if actual is None:
                    mixed += 1
                    continue
                settled += 1
                for arm in view.CLIENTS:
                    values = zip(*(r[arm] for r in program["inputs"]), strict=True)
                    timeouts = sum(max(row) > limit * 1_000_000 for row in values)
                    self.assertIn(timeouts, (0, 4))
                    errors[arm] += (timeouts == 4) != (actual == TLE)
        self.assertEqual((settled, mixed), (2312, 88))
        self.assertEqual(errors, dict(installed=106, base=84, plus=79))

    def test_only_the_two_repeated_groups_have_a_second_native_grid(self):
        payload = self.payload
        self.assertEqual(payload["authority"], "diagnostic_only")
        self.assertIs(payload["trusted_verdict_eligible"], False)
        self.assertEqual(payload["clients"], dict(installed=model.R1_CLIENT, **trial_saved_update.CLIENTS))
        self.assertEqual(payload["fresh"], "reuse")
        programs = payload["programs"]
        self.assertEqual(Counter(p["group"] for p in programs), dict(earlier=284, compute=8, reuse=8))
        self.assertEqual(len({(p["problem"], p["build"]) for p in programs}), 300)
        self.assertEqual(sum(len(p["inputs"]) for p in programs), 2220)
        for group in ("compute", "reuse"):
            seen = {f"{p['problem']}/{p['build']}/{r['sample']}" for p in programs if p["group"] == group
                    for r in p["inputs"]}
            self.assertEqual(seen, {s["name"] for s in trial_saved_update.cases(group)})
        for p in programs:
            repeated = p["group"] != "earlier"
            self.assertEqual("repeat" in p, repeated)
            self.assertTrue(all(("repeat" in r) == repeated for r in p["inputs"]))
            if not repeated:
                continue
            self.assertEqual(p["limits"], list(view.LIMITS))
            for r in p["inputs"]:
                other = r["repeat"]
                self.assertEqual(len(other["native"]), 4)
                self.assertEqual(len(other["votes"]), 8)
                pooled = []
                for a, b in zip(r["votes"], other["votes"], strict=True):
                    votes = a[1:3] + a[4:] + b[1:3] + b[4:]
                    pooled.append({"0" * 8: AC, "1" * 8: TLE}.get(votes))
                self.assertEqual(other["pooled"], pooled)
            for key in ("actual", "pooled"):
                columns = zip(*(r["repeat"][key] for r in p["inputs"]), strict=True)
                self.assertEqual(p["repeat"][key], [TLE if TLE in c else None if None in c else AC for c in columns])


class SeparateRecordings(TestCase):
    def test_repeated_two_read_history_preserves_the_worker_and_every_submission_prediction(self):
        from . import trial_uniform_results

        first = view.comparison_payload("tested", "earlier")
        second = view.comparison_payload("gather", "earlier")
        self.assertEqual(first["server"], worker.SERVER)
        self.assertEqual(second["server"], worker.SERVER)
        self.assertEqual(first["clients"]["plus"], second["clients"]["base"])
        self.assertEqual(len(first["programs"]), 300)
        batches = {}
        for a, b in zip(first["programs"], second["programs"], strict=True):
            for field in ("problem", "build", "limits", "actual", "group"):
                self.assertEqual(a[field], b[field])
            before, after = batches.setdefault(tuple(a["limits"]), ({}, {}))
            for old, new in zip(a["inputs"], b["inputs"], strict=True):
                for field in ("sample", "native", "votes", "actual", "installed"):
                    self.assertEqual(old[field], new[field])
                self.assertEqual(old.get("repeat"), new.get("repeat"))
                key = "/".join((a["problem"], a["build"], old["sample"]))
                self.assertNotIn(key, before)
                before[key], after[key] = old["plus"], new["base"]
        checks = [trial_uniform_results.repeat(before, after, limits)
                  for limits, (before, after) in batches.items()]
        self.assertEqual(sum(c["cases"] for c in checks), 2220)
        self.assertEqual(sum(c["input_limits"]["cells"] for c in checks), 17760)
        self.assertEqual(sum(c["submissions"]["cells"] for c in checks), 2400)
        self.assertFalse(any(c["submissions"]["changes"] for c in checks))
        estimates = [item for c in checks for item in c["estimates"]]
        self.assertEqual(sum(a != b for r in estimates
                             for a, b in zip(r["before_ns"], r["after_ns"], strict=True)), 8414)
        changes = [item for c in checks for item in c["input_limits"]["changes"]]
        self.assertEqual({(r["case"], r["ms"]): (sum(r["before"]), sum(r["after"])) for r in changes}, {
            ("cargoes/rust-sweep/16384/ordered/short", 4): (0, 3),
            ("sensors/gcc-batched/3145728/32/32", 8): (1, 0),
            ("xornearest/rust-trie/9/local", 4): (1, 1),
        })
        self.assertEqual(sum(a != b for r in changes for a, b in zip(r["before"], r["after"], strict=True)), 6)

    def test_target_ready_views_match_held_out_votes_and_clock_pairs(self):
        from . import trial_gather_pairs, trial_ready, trial_tested_pairs

        for name, study, cohort, missed in (
                ("tested", trial_tested_pairs, "links-grid", (4, 4, 4)),
                ("gather", trial_gather_pairs, "links-grid", (4, 4, 2)),
                ("gather", trial_gather_pairs, "routing-sum", (1, 0, 0))):
            with self.subTest(name=name, cohort=cohort):
                payload = view.comparison_payload(name, cohort)
                self.assertFalse(payload["trusted_verdict_eligible"])
                self.assertEqual((payload["comparison"], payload["fresh"]), (name, cohort))
                self.assertEqual(payload["server"], trial_ready.SERVER)
                self.assertEqual(payload["sources"]["metered"], {"wait_rusage": 256})
                self.assertEqual(payload["clients"], dict(installed=model.R1_CLIENT, **study.CLIENTS))
                programs = payload["programs"]
                self.assertEqual(len(programs), 8)
                self.assertEqual({p["group"] for p in programs}, {cohort})
                cases = {f"{p['problem']}/{p['build']}/{s['sample']}" for p in programs for s in p["inputs"]}
                self.assertEqual(cases, {s["name"] for s in study.cases(cohort)})
                counts = Counter()
                for p in programs:
                    for ms, outcome in zip(p["limits"], p["repeat"]["pooled"], strict=True):
                        if outcome is None:
                            counts["mixed"] += 1
                            continue
                        for arm in view.CLIENTS:
                            peaks = zip(*(s[arm] for s in p["inputs"]), strict=True)
                            decisions = [max(row) > ms * 1_000_000 for row in peaks]
                            self.assertEqual(len(set(decisions)), 1)
                            counts[arm] += decisions[0] != (outcome == TLE)
                self.assertEqual(counts["mixed"], 3 if cohort == "links-grid" else 4)
                self.assertEqual(tuple(counts[k] for k in ("installed", "base", "plus")), missed)

    def test_intermediate_votes_exclude_the_control_and_keep_original_estimates(self):
        for key in ("links-grid", "routing-sum"):
            with self.subTest(group=key):
                original = view.comparison_payload("gather", key)
                panel = view.comparison_payload("gather", key + "-windows")
                self.assertEqual(original["fresh"], key)
                self.assertEqual(panel["control_ms"], 256)
                self.assertEqual(panel["limits"], [12, 20, 24, 28])
                self.check_windows(original, panel)

    def check_windows(self, original, panel):
        self.assertEqual(panel["clients"], original["clients"])
        self.assertEqual(panel["server"], original["server"])
        self.assertEqual(panel["fresh"], original["fresh"] + "-windows")
        self.assertNotIn(panel["control_ms"], panel["limits"])
        for before, after in zip(original["programs"], panel["programs"], strict=True):
            self.assertEqual((after["problem"], after["build"]), (before["problem"], before["build"]))
            for old, new in zip(before["inputs"], after["inputs"], strict=True):
                for field in ("sample", "cost", *view.CLIENTS):
                    self.assertEqual(old[field], new[field])
            for program, payload in ((before, original), (after, panel)):
                self.assertEqual(program["group"], payload["fresh"])
                self.assertEqual(program["limits"], payload["limits"])
                for row in program["inputs"]:
                    for phase in (row, row["repeat"]):
                        self.assertEqual(len(phase["votes"]), len(payload["limits"]))
                        self.assertEqual(len(phase["native"]), 4)

    def test_indexed_groups_preserve_registered_cases_and_clocks_on_both_grids(self):
        from . import (trial_indexed_pairs as study, trial_links_grid, trial_owner_span, trial_ready,
                       trial_ready_window_results as windows, trial_routing_sum)

        for batch in (trial_links_grid, trial_routing_sum, trial_owner_span):
            key = batch.GROUPS[1]
            with self.subTest(group=key):
                original = view.comparison_payload("indexed", key)
                panel = view.comparison_payload("indexed", key + "-windows")
                for payload in (original, panel):
                    self.assertEqual(payload["comparison"], "indexed")
                    self.assertIs(payload["independent"], key == "owner-span")
                    self.assertFalse(payload["trusted_verdict_eligible"])
                    self.assertEqual(payload["direct_cpus"], list(study.PANELS[key].cpus))
                self.assertEqual(original["fresh"], key)
                self.assertEqual(original["server"], trial_ready.SERVER)
                self.assertEqual(original["clients"], dict(installed=model.R1_CLIENT, **study.CLIENTS))
                self.assertEqual(original["limits"], list(batch.BATCH.deadlines))
                self.assertNotIn("control_ms", original)
                self.assertEqual(panel["control_ms"], windows.CONTROL)
                self.assertEqual(panel["limits"], list(windows.LIMITS))
                names = {f"{p['problem']}/{p['build']}/{r['sample']}"
                         for p in original["programs"] for r in p["inputs"]}
                self.assertEqual(names, {s["name"] for s in study.cases(key)})
                self.check_windows(original, panel)

    def test_checked_groups_keep_the_worker_and_direct_cpu_orders_separate(self):
        from . import trial_checked_pairs, trial_reload_pairs
        for mode, study in (("checked", trial_checked_pairs), ("reload", trial_reload_pairs)):
            for key in (study.DEVELOPMENT, study.NEW):
                original = view.comparison_payload(mode, key)
                panel = view.comparison_payload(mode, key + "-windows")
                for data in (original, panel):
                    self.assertEqual(data["direct_cpus"], [4, 6])
                    self.assertIs(data["independent"], key == study.NEW)
                    self.assertEqual(data["clients"], dict(installed=model.R1_CLIENT, **study.CLIENTS))
                    self.assertFalse(data["trusted_verdict_eligible"])
                self.check_windows(original, panel)

    def test_same_pair_on_every_target_ready_problem(self):
        from . import trial_ready, trial_ready_clients as study
        original = view.comparison_payload("ready", "original")
        panel = view.comparison_payload("ready", "windows")
        for data in (original, panel):
            self.assertEqual(data["server"], trial_ready.SERVER)
            self.assertEqual(data["direct_cpus"], [4, 6])
            self.assertEqual(data["clients"], dict(installed=model.R1_CLIENT, **study.CLIENTS))
            self.assertFalse(data["independent"])
            self.assertFalse(data["trusted_verdict_eligible"])
            self.assertEqual(len(data["programs"]), 40)
            self.assertEqual(sum(len(p["inputs"]) for p in data["programs"]), 320)
            self.assertEqual({p["group"] for p in data["programs"]}, {data["fresh"]})
        self.assertEqual(panel["control_ms"], 256)
        self.assertIsNone(original["control_ms"])
        self.check_windows(original, panel)

    def check_access_grids(self, original, middle, source, group, count, new_problems, *, independent):
        from . import trial_ready
        self.assertEqual(original["fresh"], group)
        self.assertIsNone(original["control_ms"])
        self.assertEqual(middle["control_ms"], 256)
        for data in (original, middle):
            self.assertEqual(data["server"], trial_ready.SERVER)
            self.assertEqual(data["clients"], dict(installed=model.R1_CLIENT, **source.CLIENTS))
            self.assertEqual(data["direct_cpus"], [4, 6])
            self.assertIs(data["independent"], independent)
            self.assertFalse(data["trusted_verdict_eligible"])
            self.assertEqual(len(data["programs"]), 4 * count)
            self.assertEqual(sum(len(p["inputs"]) for p in data["programs"]), 32 * count)
            problems = {p["problem"] for p in data["programs"]}
            self.assertEqual(len(problems), count)
            self.assertTrue(new_problems <= problems)
            streams = sum(sum(v.values()) for v in data["sources"].values())
            self.assertEqual(streams, count * (1920 if data["control_ms"] else 3200))
        self.check_windows(original, middle)

    def test_final_rule_and_uniform_comparison_keep_the_same_worker_on_each_grid(self):
        from . import trial_terminal_pairs, trial_uniform_pairs
        for mode, source in (("terminal", trial_terminal_pairs), ("uniform", trial_uniform_pairs)):
            for group, count in (("all-ready", 12), ("price-flow", 2)):
                original = view.comparison_payload(mode, "original" if count == 12 else "price-flow")
                middle = view.comparison_payload(mode, "windows" if count == 12 else "price-flow-windows")
                self.check_access_grids(original, middle, source, group, count, {"pricebook", "parcelnet"},
                                        independent=count == 2 and mode == "terminal")

    def test_stride_only_marks_depot_and_zone_as_independent(self):
        from . import trial_stride_pairs, trial_stride_results
        for new, count in ((False, 14), (True, 2)):
            recordings = trial_stride_results.recordings(new_only=new)
            with patch.object(trial_stride_results, "recordings", return_value=recordings) as load:
                original = view.comparison_payload("stride", "depot-zone" if new else "original")
                load.assert_called_once_with(new_only=new)
                load.reset_mock()
                middle = view.comparison_payload("stride", "depot-zone-windows" if new else "windows")
                load.assert_called_once_with(new_only=new)
            self.check_access_grids(original, middle, trial_stride_pairs, "depot-zone" if new else "all-ready",
                                    count, {"depotload", "zonecut"}, independent=new)

    def test_stride_history_selects_the_same_clients_on_the_original_worker(self):
        from . import trial_stride_history, trial_stride_pairs, trial_terminal_pairs
        self.assertEqual(trial_stride_history.CLIENTS, trial_stride_pairs.CLIENTS)
        self.assertEqual(trial_stride_history.CLIENTS["base"], trial_terminal_pairs.CLIENTS["plus"])
        with patch.object(view, "compute_payload", return_value=dict(fresh="reuse")) as load, \
             redirect_stdout(StringIO()) as output:
            view.main(["--stride", "history"])
        load.assert_called_once_with(saved=True, source=trial_stride_history)
        page = output.getvalue()
        payload = json.loads(page.split('id="payload">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(payload, dict(fresh="reuse", comparison="stride", server=worker.SERVER, direct_cpus=[4, 6]))
        for label in ("마지막 접근 추적", "바이트 커서 추적"):
            self.assertIn(label, page)
        with patch.dict(trial_stride_history.CLIENTS, base=model.R1_CLIENT), self.assertRaises(Invalid):
            view.comparison_payload("stride", "history")

    def test_uniform_history_uses_its_own_server_and_recordings(self):
        from . import trial_uniform_pairs
        with patch.object(view, "compute_payload", return_value=dict(fresh="reuse")) as load, \
             redirect_stdout(StringIO()) as output:
            view.main(["--uniform", "history"])
        load.assert_called_once_with(saved=True, source=trial_uniform_pairs)
        page = output.getvalue()
        payload = json.loads(page.split('id="payload">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(payload, dict(fresh="reuse", comparison="uniform", server=worker.SERVER, direct_cpus=[4, 6]))
        with patch.dict(trial_uniform_pairs.CLIENTS, base="other"), self.assertRaises(Invalid):
            view.comparison_payload("uniform", "history")

    def test_indexed_cli_requires_one_registered_grid(self):
        for mode, keys in (("indexed", ("links-grid", "routing-sum", "owner-span")),
                           ("checked", ("owner-span", "ids-steps")), ("reload", ("ids-steps", "join-pairs"))):
            for key in keys:
                for cohort in (key, key + "-windows"):
                    with self.subTest(mode=mode, cohort=cohort), \
                         patch.object(view, "comparison_payload", return_value={}) as load, redirect_stdout(StringIO()):
                        view.main(["--" + mode, cohort])
                        load.assert_called_once_with(mode, cohort)
        for args in ([], ["earlier"], ["unknown"], ["links-grid", "--saved"], ["owner-span", "--gather"]):
            with self.subTest(args=args), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as error:
                    view.main(["--indexed", *args])
                self.assertEqual(error.exception.code, 2)

    def test_indexed_baseline_uses_the_installed_library_on_the_saved_inputs(self):
        from . import trial_indexed_baseline as source

        with patch.object(view, "compute_payload", return_value=dict(fresh="reuse")) as load, \
             redirect_stdout(StringIO()) as output:
            view.main(["--indexed-baseline"])
        load.assert_called_once_with(saved=True, source=source)
        page = output.getvalue()
        payload = json.loads(page.split('id="payload">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(payload, dict(fresh="reuse", comparison="baseline", server=worker.SERVER, direct_cpus=[0, 2]))
        for label in ("설치판 직접", "인덱스 실험판", "바이트 단위로 동일"):
            self.assertIn(label, page)
        with patch.dict(source.CLIENTS, base="other"), self.assertRaisesRegex(Invalid, "installed baseline"):
            view.comparison_payload("baseline", "overall")

    def test_indexed_baseline_cannot_select_or_combine_groups(self):
        for args in (["earlier"], ["--saved"], ["--tested"], ["--gather"], ["--indexed", "owner-span"]):
            with self.subTest(args=args), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as error:
                    view.main(["--indexed-baseline", *args])
                self.assertEqual(error.exception.code, 2)
        for cohort in ("earlier", "links-grid", "owner-span-windows"):
            with self.subTest(cohort=cohort), self.assertRaises(Invalid):
                view.comparison_payload("baseline", cohort)

    def test_refuse_incompatible_clients_and_cohorts(self):
        for args in (dict(gather="unknown"), dict(tested="routing-sum"), dict(tested="links-grid", saved=True),
                     dict(tested="links-grid-windows"), dict(gather="earlier-windows"),
                     dict(indexed="earlier"), dict(indexed="earlier-windows"), dict(indexed="unknown"),
                     dict(indexed="owner-span-windows-windows"), dict(indexed="links-grid", compute=True),
                     dict(indexed="owner-span", gather="links-grid"), dict(gather="owner-span"),
                     dict(tested="owner-span-windows"), dict(indexed_baseline=True, indexed="owner-span"),
                     dict(indexed_baseline=True, saved=True), dict(indexed_baseline="earlier"),
                     dict(gather="links-grid", tested="links-grid"), dict(checked="earlier"),
                     dict(checked="routing-sum"), dict(checked="owner-span", indexed="owner-span"),
                     dict(indexed="ids-steps"), dict(checked="ids-steps-windows-windows"),
                     dict(reload="owner-span"), dict(reload="join-pairs", checked="ids-steps"),
                     dict(ready="join-pairs"), dict(ready="original", indexed_baseline=True),
                     dict(terminal="history"), dict(terminal="price-flow", ready="windows"),
                     dict(uniform="earlier"), dict(uniform="history", indexed_baseline=True),
                     dict(uniform="windows", terminal="price-flow"), dict(stride="price-flow"),
                     dict(stride="history", uniform="history"), dict(stride="depot-zone", saved=True),
                     dict(stride="depot-zone-windows-windows"), dict(terminal="depot-zone")):
            with self.subTest(args=args), self.assertRaises(Invalid):
                view.html(**args)
