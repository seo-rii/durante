"""Check that the offline operand view preserves the evidence in each direct study."""
from unittest import TestCase
from unittest.mock import patch

from . import operand_view as view, trial_operand_score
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
