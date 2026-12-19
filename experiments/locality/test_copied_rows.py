"""Hold the instruction count fixed while varying the row cycle and result register."""
from collections import defaultdict
from hashlib import sha256
from unittest import TestCase

from . import revision, trial_counters, trial_rows
from .copied_rows import STUDY


class CopiedRowControls(TestCase):
    def test_six_distinct_builds_share_the_same_instruction_oracle(self):
        plan = STUDY.plan()
        empty = sha256(b"").hexdigest()
        oracle = dict(size=0, stdin=empty, stdout=empty, instructions=96_469_005)
        self.assertEqual(plan["samples"], {"empty": oracle})
        self.assertEqual(STUDY.clients, trial_rows.CLIENTS)
        builds = plan["builds"]
        self.assertEqual(len(builds), 6)
        self.assertEqual(len({build["binary"] for build in builds.values()}), 6)
        self.assertCountEqual(STUDY.labels(), [f"{name}/empty" for name in builds])
        for bits in (12, 19, 22):
            for form, register in (("direct", "%r8d"), ("copied", "%r13d")):
                command = builds[f"{form}-{bits}"]["command"]
                self.assertIn(f"-DCYCLE={1 << bits}", command)
                self.assertIn(f"-DRESULT={register}", command)

    def test_copy_recovers_the_direct_delay_without_changing_other_counters(self):
        report = STUDY.registered_score()
        self.assertEqual((report["authority"], report["launches"]), ("diagnostic_only", 144))
        for case in STUDY.labels():
            pair = report["arms"]["base"]["timings"][case]
            self.assertEqual([len(t["references"]) for t in pair], [8, 8], case)
            self.assertEqual([t["work"] for t in pair], [96_469_005] * 2, case)
        for cpu, run in zip((0, 2), revision.read(STUDY.archive), strict=True):
            self.assertEqual(run["meta"]["cpu"], cpu)
            delays, stable = defaultdict(list), {}
            for row in run["rows"]:
                if row["arm"] == "native":
                    continue
                case = row["case"]
                counters = {k: row[k] for k in trial_counters.FIELDS}
                counters["activity"] = row["activity"].copy()
                delays[case, row["arm"]].append(counters["activity"].pop("load_delay_x4"))
                self.assertEqual(counters, stable.setdefault(case, counters), case)
            previous = 0
            for bits in (12, 19, 22):
                direct, copied = f"direct-{bits}/empty", f"copied-{bits}/empty"
                with self.subTest(cpu=cpu, bits=bits):
                    delay = delays[direct, "base"][0]
                    self.assertGreater(delay, previous)
                    for case, arm in ((direct, "base"), (direct, "plus"), (copied, "plus")):
                        self.assertEqual(delays[case, arm], [delay, delay])
                    self.assertEqual(delays[copied, "base"], [0, 0])
                    previous = delay
