"""Check that the offline operand view preserves the evidence in each direct study."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, operand_view as view, phase_summary, trial_compute_pairs,
               trial_judge_grid, trial_limits, trial_operand_score, trial_v15r1 as worker)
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
