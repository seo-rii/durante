"""Keep rerouting and maximum sums on their own registered worker requests."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from . import (default_model as model, trial_limits as limits, trial_links_grid as previous,
               trial_ready as worker, trial_routing_sum as study, trial_v15r1 as original)
from collect import Invalid


class RoutingAndSum(TestCase):
    def test_direct_and_worker_inputs_match(self):
        self.assertEqual(study.GROUPS, ("routing-sum-native", "routing-sum"))
        self.assertTrue(set(study.GROUPS).isdisjoint((*original.GROUPS, *previous.GROUPS)))
        self.assertEqual(study.registrations(), dict(previous_cases=2626, cases=64, binaries=8, inputs=16))
        self.assertEqual(set(study.BATCH.studies), {"rerouting", "bestsum"})
        self.assertEqual(study.BATCH.deadlines, (2, 4, 8, 16, 32, 64, 128, 256))
        specs = limits.registered(study.BATCH)
        self.assertEqual(len({digest for s in specs for digest in s["fixed"]}), 512)
        direct = study.cases()
        self.assertEqual(model.fingerprint(direct), study.DIRECT)
        answers = {s["case"]: (s["binary_sha256"], s["input_sha256"], s["expected_sha256"]) for s in specs}
        self.assertEqual({r["name"]: (r["binary"], r["stdin"], r["stdout"]) for r in direct}, answers)

    def test_both_cpus_expand_one_packet_file(self):
        native, metered = study.GROUPS
        specs = limits.registered(study.BATCH)
        reverse = [specs[i ^ 1] for i in range(len(specs))]
        for cpu in (0, 2):
            self.assertEqual(worker.schedule(native, cpu), specs)
            self.assertEqual(worker.schedule(metered, cpu), reverse + specs if cpu else specs + reverse)
        for group in study.GROUPS:
            args = ["capture", "--check", "requests.gz", "--cpu", "2", "--group", group]
            with patch("sys.argv", args), patch.object(limits, "check") as check:
                worker.main()
                check.assert_called_once_with(Path("requests.gz"), specs)
            for cpu in (False, 2.0, 1):
                with self.subTest(group=group, cpu=cpu), self.assertRaises(Invalid):
                    worker.schedule(group, cpu)

    def test_reordered_requests_and_substituted_answers_are_rejected(self):
        specs = limits.registered(study.BATCH)
        swapped = [specs[1], specs[0], *specs[2:]]
        with patch.object(limits.revision, "read", return_value=swapped):
            with self.assertRaisesRegex(Invalid, "registration"):
                worker.schedule(study.GROUPS[0], 0)
        # Even if the request list passes validation, direct cases have a separate pin.
        changed = [dict(specs[0], expected_sha256="0" * 64), *specs[1:]]
        with patch.object(limits, "registered", return_value=changed), self.assertRaisesRegex(Invalid, "cases"):
            study.cases()

    def test_earlier_build_and_mixed_schedules_are_rejected(self):
        native, metered = study.GROUPS
        invalid = [(False, study.GROUPS), (True, study.GROUPS[::-1])]
        for old_native, old_metered in (original.REUSE, previous.GROUPS):
            invalid.extend(((True, (old_native, metered)), (True, (native, old_metered))))
        for ready, pair in invalid:
            with self.subTest(ready=ready, pair=pair), self.assertRaisesRegex(Invalid, "unregistered build"):
                worker.recording({}, set(), ready=ready, pair=pair)
        old_native, old_metered = previous.GROUPS
        with self.assertRaisesRegex(Invalid, "metered requests"):
            worker.checked(worker.read(old_metered, 0), metered, 0, set())
        with self.assertRaisesRegex(ValueError, "wrong accepted result|different fixed requests"):
            worker.checked(worker.read(old_native, 2), native, 2, set())
