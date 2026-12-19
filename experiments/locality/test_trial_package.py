"""Keep the packaged worker's votes and reports bound to their own server and requests."""
from copy import deepcopy
from unittest import TestCase

from . import trial_installed, trial_limits as limits, trial_package as package, worker_replay
from collect import Invalid


class Package(TestCase):
    def test_registered_orders_and_cpu_selection(self):
        specs = limits.registered(limits.UNSEEN)
        self.assertEqual(len(specs), 72)
        for cpu in (0, 2):
            self.assertEqual(package.schedule("native", cpu), specs)
            metered = package.schedule("metered", cpu)
            self.assertEqual(len(metered), 144)
            self.assertEqual(metered, trial_installed.alternating(cpu, specs))
        for kind, cpu in (("other", 0), ("native", 1), ("native", False), ("metered", 0.0)):
            with self.subTest(kind=kind, cpu=cpu), self.assertRaises(Invalid):
                package.schedule(kind, cpu)

    def test_original_votes_stay_bound_to_the_original_server(self):
        batch = limits.UNSEEN
        votes = limits.read(0, batch)
        limits.validate(votes, 0, limits.registered(batch), deadlines=batch.deadlines)
        self.assertNotEqual(votes["meta"]["sha256"]["server"], package.SERVER)
        with self.assertRaises(Invalid):
            package.checked(votes, "native", 0, set())

    def test_new_archives_pass_only_the_package_checks(self):
        batch = limits.UNSEEN
        specs = limits.registered(batch)
        native, metered = package.read("native", 0), package.read("metered", 0)
        self.assertEqual(native["meta"], metered["meta"])
        self.assertEqual(native["meta"]["sha256"], {"server": package.SERVER})
        seen = set()
        package.checked(native, "native", 0, seen)
        package.checked(metered, "metered", 0, seen)
        self.assertEqual(len(seen), 72 * len(batch.deadlines) * 3 + 144)
        with self.assertRaisesRegex(Invalid, "different worker"):
            limits.validate(native, 0, specs, deadlines=batch.deadlines)
        packets = [s["packet"] for s in trial_installed.alternating(0, specs)]
        with self.assertRaisesRegex(Invalid, "different worker"):
            worker_replay.check_header(metered, count=len(packets), requests=limits.model.fingerprint(packets),
                                       expected_kernel=limits.WORKER_KERNELS[batch.registration])

    def test_same_server_targets_for_all_clients(self):
        native, measured, reports = package.measurements()
        scores = package.score(native, measured)
        self.assertEqual(scores["authority"], "diagnostic_only")
        self.assertEqual(scores["server"], package.SERVER)
        self.assertEqual(scores["native_launches"], 3456)
        self.assertEqual(scores["metered_launches"], len(reports))
        self.assertEqual(len(reports), 288)
        self.assertEqual(scores["acquisition"]["both_ns"], scores["metered_cpu_ns"])
        installed = scores["installed"]
        self.assertEqual(installed["absolute"]["raw"]["within"]["130"], 4)
        for client, ratios, submissions in (("installed", 30, 89), ("control", 31, 89), ("dispatch", 31, 88)):
            result = scores[client]
            self.assertEqual((result["cases"], result["completed"]), (72, 72))
            self.assertEqual(result["absolute"]["worker"], installed["absolute"]["worker"])
            self.assertEqual(result["absolute"]["projected"]["within"]["130"], 57)
            self.assertEqual(result["method_ratios"]["projected"]["within"]["130"], ratios)
            self.assertEqual(result["order"]["agreed_125"]["projected"]["both"], 13)
            for cpu, native_correct in ((0, 556), (2, 554)):
                actual = result["decisions"][f"worker_cpu{cpu}"]
                self.assertEqual(actual, installed["decisions"][f"worker_cpu{cpu}"])
                self.assertEqual((actual["n"], actual["correct"]), (561, native_correct))
                predicted = result["decisions"][f"projected_cpu{cpu}"]
                self.assertEqual((predicted["missed_timeouts"], predicted["false_timeouts"]), (10, 4))
                submission = result["submissions"]["readings"][f"projected_cpu{cpu}"]
                self.assertEqual((submission["n"], submission["correct"], submission["separated"]),
                                 (95, submissions, 2))

        overlap = scores["dispatch_deadline_overlap"]
        self.assertEqual((overlap["shared"], overlap["changed"], overlap["both_mixed"]), (548, 0, 5))
        for cpu in ("cpu0", "cpu2"):
            before, after = overlap["original"][cpu], overlap["package"][cpu]
            self.assertEqual(before["shared"], after["shared"])
            for part, size, errors in ((before["shared"], 548, 5), (before["exclusive"], 10, 1),
                                       (after["exclusive"], 13, 9)):
                self.assertEqual((part["n"], part["correct"]), (size, size - errors))
            self.assertEqual(after["shared"]["correct"] + after["exclusive"]["correct"],
                             scores["dispatch"]["decisions"][f"projected_{cpu}"]["correct"])

    def test_header_rejects_wrong_server_cpu_or_runtime(self):
        original = limits.read(0, limits.UNSEEN)["meta"]
        for kind in ("native", "metered"):
            data = package.read(kind, 0)
            for change in (dict(sha256=original["sha256"]), dict(cpu=2), dict(cpu=False),
                           dict(runtime="sha256:" + "0" * 64), dict(aslr_disabled=True)):
                invalid = dict(data, meta=dict(data["meta"], **change))
                with self.subTest(kind=kind, change=change), self.assertRaises(Invalid):
                    package.checked(invalid, kind, 0, set())

    def test_metered_order_packet_output_and_engine(self):
        data = package.read("metered", 0)
        for change in ("order", "packet", "output", "profile"):
            invalid = deepcopy(data)
            rows = invalid["rows"]
            if change == "order":
                rows[0], rows[1] = rows[1], rows[0]
            elif change == "packet":
                rows[0]["request_sha256"] = "0" * 64
            elif change == "output":
                rows[0]["stdout_sha256"] = "0" * 64
            else:
                rows[0]["result"]["work_measurement"]["engine_profile"] = "dynamorio-11.3-durante-v14r1-vm32m"
            with self.subTest(change=change), self.assertRaises(ValueError):
                package.checked(invalid, "metered", 0, set())

    def test_native_deadline_order_fixed_packet_and_accepted_output(self):
        data = package.read("native", 0)
        for change in ("order", "packet", "output"):
            invalid = deepcopy(data)
            trials = invalid["rows"][0]["trials"]
            if change == "order":
                trials[0], trials[1] = trials[1], trials[0]
            elif change == "packet":
                # Keep all three repeats consistent so only the registration can catch the substitution.
                digest = trials[0]["receipt"]["request_sha256"]
                for trial in trials:
                    if trial["receipt"]["request_sha256"] == digest:
                        trial["receipt"]["request_sha256"] = "0" * 64
            else:
                accepted = next(t["receipt"] for t in trials if t["receipt"]["result"]["status"] == "Accepted")
                accepted["stdout_sha256"] = "0" * 64
            with self.subTest(change=change), self.assertRaises(ValueError):
                package.checked(invalid, "native", 0, set())

    def test_reused_streams_within_and_across_archives(self):
        native, metered = package.read("native", 0), package.read("metered", 0)
        seen = set()
        package.checked(native, "native", 0, seen)
        rows = metered["rows"]
        for digest in (rows[1]["sse_sha256"], native["rows"][0]["trials"][0]["receipt"]["sse_sha256"]):
            rows[0]["sse_sha256"] = digest
            with self.subTest(digest=digest), self.assertRaisesRegex(Invalid, "reused"):
                package.checked(metered, "metered", 0, seen.copy())
