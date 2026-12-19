"""Verify historical width registrations without executing or pricing a solver."""
from collections import Counter
from unittest import TestCase, mock

from experiments.locality import transfer, width_holdout as study
from experiments.locality.archive_panel import digest


class Registration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_coverage_and_independent_boot_series(self):
        transfer.check_reference(study, self.rows)
        pairs = {(r["binary_sha256"], r["input_sha256"]) for r in self.rows}
        self.assertEqual(study.model.fingerprint(sorted(pairs)), study.ENROLLMENT)
        self.assertEqual(Counter(r["panel"] for r in self.rows), {study.INNER: 7, study.LATENCY: 6, study.SCALE: 4})
        self.assertEqual(len({b for b, _ in pairs}), 3)
        self.assertEqual(len({s for _, s in pairs}), 7)
        self.assertTrue({s for _, s in pairs}.isdisjoint(study.size.CUTOFF))
        for row in self.rows:
            reps = 5 if row["panel"] == study.LATENCY else 7
            self.assertEqual((len(row["gce_samples_ns"]), len(row["peer_samples_ns"])), (reps, reps))
            self.assertNotIn("limits", row)
            self.assertEqual(row["problem"], "3610093")

    def test_shared_input_and_historical_split_are_visible(self):
        shared = [r for r in self.rows if r["shared_input_with"]]
        self.assertEqual([(r["input_sha256"], r["solver"], r["shared_input_with"]) for r in shared],
                         [(study.SHARED, "accumulator", "crossed_byte_store/ct")])
        self.assertEqual(sum(r["input_sha256"] == study.SHARED for r in self.rows), 1)
        self.assertEqual(Counter((r["pattern"], r["original_split"]) for r in self.rows if r["original_split"]),
                         {("low", "training"): 2, ("inside", "holdout"): 2})

    def test_exact_source_selection_and_coin_oracles(self):
        def build(args, source, flags, key):
            row = next(r for r in self.rows if r["binary_sha256"] == key)
            self.assertEqual(digest(source.read_bytes()), row["source_sha256"])
            defines = ["-DCOIN_FIRST"] if row["solver"] == "coin-first" else []
            self.assertEqual(flags, [*study.orders.FLAGS, *defines])
            return key.encode()

        with mock.patch.object(study.order_holdout, "build", side_effect=build) as compiler:
            packets = list(study.inputs(self.rows, None, with_oracle=True))
            self.assertEqual(compiler.call_count, 3)
        self.assertEqual(len(packets), 17)
        for row, elf, data, oracle in packets:
            self.assertEqual(elf, row["binary_sha256"].encode())
            self.assertEqual(digest(data), row["input_sha256"])
            self.assertEqual(digest(oracle), row["expected_sha256"])
            n, count, *coins = map(int, data.split())
            self.assertEqual(count, 6)
            base = coins[1]
            self.assertEqual(coins, [base ** i for i in range(6)])
            # The largest denomination can occur repeatedly. Every lower
            # digit must be below base, or a larger coin improves the answer.
            answer = n // coins[-1] + sum((n // c) % base for c in coins[:-1])
            self.assertEqual(oracle, f"{answer}\n".encode())

    def test_changed_registration_cannot_reach_compiler(self):
        changed = [dict(self.rows[0], input_sha256="0" * 64), *self.rows[1:]]
        with mock.patch.object(study.order_holdout, "build") as build, self.assertRaisesRegex(ValueError, "holdout"):
            next(study.inputs(changed, None))
        build.assert_not_called()
        with mock.patch.object(study.shape_holdout, "enrolled_pairs", return_value=set()), \
                self.assertRaisesRegex(ValueError, "earlier"):
            study.enrollment()


class Journal(TestCase):
    def test_schedule_and_direct_native_execution(self):
        for panel in study.PANELS:
            acq = study.PANELS[panel]
            plan = study.registration(panel)[1]
            key = next(iter(plan["cases"]))
            plan = dict(plan, cases={key: plan["cases"][key]})
            trials, traces = [], []
            for index, arm in enumerate(reversed(plan["protocol"]["rounds"])):
                pid = 10 + index
                trials.append(dict(index=index, case=key, arm=arm, pid=pid, exit_code=0,
                                   stdout_sha256=plan["cases"][key]["expected_sha256"], user_us=2, system_us=1))
                if arm == "native":
                    traces.append(f"[001] sched_process_exec: filename=/var/tmp/durante-pr/bin/{key} "
                                  f"pid={pid} old_pid={pid}")

            def samples(records, events):
                return study.size.capacity_samples(panel, plan, "repeat", records, "\n".join(events), acquisition=acq)

            self.assertEqual(samples(trials, traces)[key], [3000] * acq.repetitions)
            for invalid in (traces[:-1], traces + traces[:1], [s.replace("[001]", "[002]") for s in traces]):
                with self.subTest(panel=panel), self.assertRaises(ValueError):
                    samples(trials, invalid)
            for change in (dict(index=1), dict(arm="rep"), dict(user_us=False), dict(exit_code=1),
                           dict(stdout_sha256="wrong"), dict(work_measurement={})):
                with self.subTest(panel=panel, change=change), self.assertRaises(ValueError):
                    samples([dict(trials[0], **change), *trials[1:]], traces)
