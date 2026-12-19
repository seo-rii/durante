"""Replay the layout comparison and reject mixed schedules or inconsistent prefixes."""
from copy import deepcopy
from unittest import TestCase

from . import default_model as model, revision, solver_layout as study


class SolverLayout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(study.ARCHIVE)
        cls.result = study.score(cls.data)

    def test_repeats_and_read_boundaries(self):
        self.assertEqual(model.fingerprint(self.data),
                         "ef952a0c7ef932a0b159ff28ca1e440c83c818ba33b1c85c7d2b75fcbc93d8de")
        self.assertEqual((self.result["launches"], self.result["inputs"]), (1152, 12))
        for clock in ("plain", "live"):
            group = self.result["fixed"][clock]
            self.assertEqual((group["unchanged"], group["max_pct"]), (12, 0))
            self.assertEqual(sum(item["selected"] for item in group["cases"]), 6)
            self.assertTrue(all(item["distinct_instructions"] == 1 for item in group["cases"]))
        plain, live = (self.result["random"][k] for k in ("plain", "live"))
        self.assertEqual((plain["unchanged"], plain["max_pct"]), (1, 3.04839))
        self.assertEqual((live["unchanged"], live["max_pct"]), (3, 1.56558))
        self.assertEqual(sum(c["before"] > 1 for c in live["cases"]), 4)
        self.assertEqual(sum(c["after"] > 1 for c in live["cases"]), 4)
        rust = [c for c in live["cases"] if "RUST2024" in c["case"]]
        self.assertEqual([(c["before"], c["after"]) for c in rust], [(24, 1), (24, 1)])

    def test_local_cost_is_not_used_as_a_price(self):
        data = deepcopy(self.data)
        for row in data["observations"]:
            row.update(cpu_ns=1, wall_ns=1 << 61)
        self.assertEqual(study.score(data), self.result)

    def test_registration_and_execution_order(self):
        for mutate in (
            lambda d: d["selection"]["direct"]["estimates"]["stable"][0].append(17),
            lambda d: d["meta"]["inputs"][0].update(input_sha256="0" * 64),
            lambda d: d["meta"]["inputs"].pop(),
            lambda d: d["meta"].update(model="other"),
            lambda d: d["observations"].pop(),
            lambda d: d["observations"].reverse(),
            lambda d: d["observations"][0].update(clock=1),
            lambda d: next(r for r in d["observations"] if r["clock"])["split"].update(after=1),
            lambda d: next(r for r in d["observations"] if not r["clock"])["split"].update(instructions=0),
        ):
            data = deepcopy(self.data)
            mutate(data)
            with self.subTest(change=mutate), self.assertRaises(ValueError):
                study.score(data)
