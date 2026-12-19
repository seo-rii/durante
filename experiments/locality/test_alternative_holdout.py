"""Check alternative implementations and the native-only Milan receipts."""
from collections import Counter
from unittest import TestCase, mock

from experiments.locality import alternative_holdout as study, transfer


class Registration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_disjoint_pairs_but_seven_shared_inputs(self):
        transfer.check_reference(study, self.rows)
        prior = study.prior_pairs()
        self.assertEqual(len(prior), 1723)
        self.assertEqual(Counter(r["solver"] for r in self.rows), dict(rice_window=4, scrivener_lifting=4))
        self.assertEqual(len({r["input_sha256"] for r in self.rows}), 8)
        self.assertEqual(len({r["binary_sha256"] for r in self.rows}), 2)
        self.assertEqual([r["case"] for r in self.rows if "original" not in r], ["rice/uniform/rice_window"])
        for r in self.rows:
            key, elf = r["input_sha256"], r["binary_sha256"]
            self.assertNotIn((elf, key), prior)
            self.assertEqual(sum(b == elf for b, _ in prior), 31 if r["solver"] == "scrivener_lifting" else 0)
            self.assertEqual(any(i == key for _, i in prior), "original" in r)
            if "original" in r:
                self.assertIn((r["original"]["binary_sha256"], key), prior)
            for field in ("gce_samples_ns", "peer_samples_ns"):
                self.assertEqual(len(r[field]), 9)
                if "original" in r:
                    self.assertEqual(len(r["original"][field]), 3)

    def test_reused_pair_and_changed_inputs_rejected(self):
        first = self.rows[0]
        reused = {(first["binary_sha256"], first["input_sha256"])}
        with mock.patch.object(study, "prior_pairs", return_value=reused), self.assertRaisesRegex(ValueError, "reused"):
            study.references()
        for key in ("binary_sha256", "input_sha256", "expected_sha256", "source_sha256", "peer_samples_ns"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "alternative registration"):
                next(study.inputs([{**first, key: None}, *self.rows[1:]], None))

    def test_exact_join_and_strict_two_boot_order(self):
        original = dict(binary_sha256="old", gce_samples_ns=[3, 4], peer_samples_ns=[3, 4])
        row = dict(problem="p", input_sha256="i", gce_samples_ns=[1, 2], peer_samples_ns=[1, 2], original=original)
        prior = {("old", "i"): 2}
        result = study.ordering([row, {"input_sha256": "calibration"}], [1, 1], prior)
        self.assertEqual((result["pairs"], result["stable"], result["stable_correct"]), (1, 1, 1))
        self.assertEqual(study.ordering([row], [2], prior)["predicted_ties"], 1)
        self.assertEqual(study.ordering([dict(row, peer_samples_ns=[3])], [1], prior)["stable"], 0)
        with self.assertRaises(KeyError):
            study.ordering([row], [1], {("other", "i"): 2})


class Receipts(TestCase):
    def samples(self, *, change=None, cpu=1, extra="", drop=0, omit=False):
        case = dict(case_id="p/i", program="p", submission="s", stdin_sha256="in", stdout_sha256="out",
                    reference_elf_sha256="old", submission_elf_sha256="new")
        plan = dict(cpu=1, cases=[case], reference_rounds=1, submission_rounds=1)
        frozen = dict(plan_sha256="plan", hashes=dict(p="old", s="new"))
        trials = []
        for n, program in enumerate("psps"):
            trials.append(dict(case_id="p/i", sequence=n, role="reference" if program == "p" else "submission",
                               kind="profile" if n < 2 else "native", rep=n // 2, program=program,
                               elf_sha256=frozen["hashes"][program], stdin_sha256="in", stdout_sha256="out",
                               exit_code=0, launcher_pid=n + 1, user_us=n + 1, sys_us=1, cpu_us=n + 2))
        trials[-1].update(change or {})
        run = dict(placement=dict(cpu=1, machine="x86_64", boot_sha256="boot"), cgroup_allowed_cpus="1",
                   cpu_steal_ticks=0, plan_sha256="plan", rows=trials[:-1] if omit else trials)
        trace = ("[001] sched_process_exec: filename=/p pid=3\n"
                 f"[{cpu:03d}] sched_process_exec: filename=/s pid=4\n" + extra)
        stats = f"overrun: 0\ncommit overrun: 0\ndropped events: {drop}\n" * 2
        return study.samples(plan, frozen, run, trace, stats)[1]

    def test_only_native_wait4_rounds_supply_cpu(self):
        self.assertEqual(self.samples(), {("p/i", "reference"): [4000], ("p/i", "submission"): [5000]})
        for key, val in dict(sequence=1, rep=True, kind="profile", role="reference", program="p", exit_code=1,
                             cpu_us=6, sys_us=True, user_us=-1, launcher_pid=3, elf_sha256="old",
                             stdin_sha256="other", stdout_sha256="wrong").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.samples(change={key: val})
        for opts in (dict(cpu=0), dict(extra="[001] sched_process_exec: filename=/drrun pid=4"),
                     dict(drop=1), dict(omit=True)):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.samples(**opts)
