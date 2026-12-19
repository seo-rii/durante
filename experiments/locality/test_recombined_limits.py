"""Offline checks of the worker grid complement and its ordinary native votes."""
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import recombined_limits as study
from experiments.locality.contest import AC, TLE
from experiments.locality.test_deadline_holdout import response


class Registration(TestCase):
    def test_prior_pins_others_and_deduplicates_shared_width_cases(self):
        shape = {("a", str(i)) for i in range(3388)}
        earlier = shape | {("a", "inventory"), ("a", "size")}
        sizes = [dict(binary_sha256="a", input_sha256="size")]
        # The third width row has a shared input but an unseen pairing.
        plan = dict(cases={i: dict(elf_sha256=b, stdin_sha256=h)
                           for i, (b, h) in enumerate([("a", "size"), ("b", "0"), ("b", "size")])})
        width = {("b", "size")}
        cutoff = dict(binaries=dict(solver="c"))
        fixtures = [("cutoff", dict(stdin="data"))]
        pairs = earlier | width | {("c", study.digest(b"data"))}
        pin = study.model.fingerprint
        with mock.patch.object(study.shape_holdout, "enrolled_pairs", return_value=shape), \
                mock.patch.object(study.inventory_holdout, "selected", return_value={("a", "inventory")}), \
                mock.patch.object(study.size_holdout, "enrollment", return_value=(sizes, {})), \
                mock.patch.object(study.width_holdout, "registration", return_value=({}, plan)), \
                mock.patch.object(study.width_holdout, "PRIOR", pin(sorted(earlier))), \
                mock.patch.object(study.width_holdout, "ENROLLMENT", pin(sorted(width))), \
                mock.patch.object(study.cutoff, "metadata", return_value=({}, cutoff, {})), \
                mock.patch.object(study.cutoff, "fixtures", return_value=fixtures), \
                mock.patch.object(study, "PRIOR", pin(sorted(pairs))):
            self.assertEqual(study.prior_pairs(None), pairs)
            with mock.patch.dict(cutoff["binaries"], solver="d"), self.assertRaisesRegex(ValueError, "history"):
                study.prior_pairs(None)
            plan["cases"].pop(2)
            with self.assertRaisesRegex(ValueError, "width enrollment"):
                study.prior_pairs(None)
            sizes.clear()
            with self.assertRaisesRegex(ValueError, "earlier width"):
                study.prior_pairs(None)

    def test_select_only_new_pairings_of_known_binaries_and_inputs(self):
        item = dict(stdin="a\nb\n", limits_ms=[1, 2, 3, 4])
        plan = dict(protocol=dict(target="coin-control"), inputs={"s": item, "coin-control": {}},
                    binaries={"two-row": "old", "full16": "other"})
        docs = {"plan.json": plan, "registration.json": {"payload": {"bin/two-row": "old", "bin/full16": "other"}}}
        key = study.digest(item["stdin"].encode())
        prior = {("old", key), ("other", "previous")}
        self.assertEqual(list(study.grid(docs, prior)), [("s", "full16", item, ("other", key))])
        for changed in (prior | {("other", key)}, {("old", key)}, {("other", "previous")}, {("old", "previous")}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                list(study.grid(docs, changed))
        with mock.patch.dict(item, limits_ms=[1, 3, 4]), self.assertRaisesRegex(ValueError, "grid"):
            list(study.grid(docs, prior))
        with mock.patch.dict(docs["registration.json"]["payload"], {"bin/full16": "changed"}), \
                self.assertRaisesRegex(ValueError, "solver"):
            list(study.grid(docs, prior))

    def test_unpinned_registration_is_rejected_before_receipts_or_build(self):
        with self.assertRaisesRegex(ValueError, "sources"):
            study.references()
        with mock.patch.object(study, "prior_pairs", return_value=set()), \
                mock.patch.object(study.margin, "source", return_value=b"source"), \
                mock.patch.object(study.deadline, "read", return_value=b"{}"), \
                mock.patch.object(study.worker, "journal") as journal, \
                self.assertRaisesRegex(ValueError, "registration"):
            study.references("root")
        journal.assert_not_called()
        with mock.patch.object(study.order_holdout, "build") as build, self.assertRaisesRegex(ValueError, "holdout"):
            next(study.inputs([], None))
        build.assert_not_called()

    def test_coin_controls_stay_in_the_original_schedule_only(self):
        protocol = dict(solvers=["a", "b"], target="control", target_solver="c", target_ms=[17],
                        grid_repeats=3, target_repeats=7)
        plan = dict(protocol=protocol, inputs=dict(s=dict(grid_ms=[4, 8]), control=dict(grid_ms=[])))
        grid = [("s", s, ms) for s in ("a", "b") for ms in (4, 8)]
        target = ("control", "c", 17)
        for boot, order in (("primary", [*grid, target]), ("repeat", [target, *reversed(grid)])):
            self.assertEqual(list(study.schedule(plan, boot)),
                             [[i, *slot] for i in range(3) for slot in order] + [[i, *target] for i in range(3, 7)])

    def test_verified_elf_and_every_original_http_limit(self):
        binary = b"ELF"
        row = dict(solver="s16a32", problem="edit-live", stdin="a\nb\n", oracle="1\n", output="1\n",
                   binary_sha256=study.digest(binary), source_sha256=study.digest(b"source"),
                   input_sha256=study.digest(b"a\nb\n"), oracle_sha256=study.digest(b"1\n"))
        row["limits"] = [study.deadline.cell("case", str(ms), ms, study.margin.request_sha(row, binary, ms))
                         for ms in (9, 15, 24, 48)]
        args = SimpleNamespace(sources="root")
        with mock.patch.object(study.margin, "source", return_value=b"source"), \
                mock.patch.object(study.order_holdout, "build", return_value=binary) as build:
            with mock.patch.object(study, "REFERENCE", study.model.fingerprint([row])):
                self.assertEqual(list(study.inputs([row], args)), [(row, binary, b"a\nb\n")])
                self.assertEqual(list(study.inputs([row], args, with_oracle=True)), [(row, binary, b"a\nb\n", b"1\n")])
            self.assertEqual(build.call_args.args[2:], ([*study.orders.FLAGS, "-DCELL_BITS=16", "-DARITH_BITS=32",
                                                       "-DCARRY_LEFT=0"], row["binary_sha256"]))
            row["limits"][-1]["request_sha256"] = "changed"
            with mock.patch.object(study, "REFERENCE", study.model.fingerprint([row])), \
                    self.assertRaisesRegex(ValueError, "HTTP request"):
                next(study.inputs([row], args))


class NativeJournal(TestCase):
    def collect(self, change=None):
        plan = dict(protocol=dict(solvers=["full16"], repetitions=3), inputs=dict(s=dict(limits_ms=[4, 8])))
        row = dict(oracle="1\n", output="1\n", limits=[study.deadline.cell("case", str(ms), ms, None) for ms in (4, 8)])
        cells = {("s", "full16", c["limit_ms"]): (row, c) for c in row["limits"]}

        def journal(sources, panel, docs, boot, seen):
            batch = []
            for i, slot in enumerate(study.schedule(plan, boot)):
                ms = slot[-1]
                elapsed = 5_000_000 + (1000 if boot == "repeat" else 0) + i * 2000
                receipt = response(elapsed, TLE, "cpu_time_final") if ms == 4 else response(elapsed)
                req = dict(receipt=receipt, stdout="" if ms == 4 else "1\n", request_sha256=str(ms))
                batch.append((i, slot, receipt, req))
            if change and boot == "repeat":
                change(batch)
            return batch

        with mock.patch.object(study.worker, "journal", journal):
            study.attach(None, study.worker.EDIT, {"plan.json": plan}, cells, set())
        return row

    def test_keep_all_votes_including_the_highest_limit(self):
        row = self.collect()
        self.assertTrue({"ample", "gce_samples_ns", "peer_samples_ns"}.isdisjoint(row))
        for cell, verdict in zip(row["limits"], (TLE, AC), strict=True):
            self.assertEqual([(t["boot"], t["rep"], t["status"]) for t in cell["trials"]],
                             [(b, i, verdict) for b in study.deadline.BOOTS for i in range(3)])
        study.limit_stability.check_registrations([dict(row, binary_sha256="bin", input_sha256="in")], 1, 2)

    def test_missing_reordered_or_changed_native_record(self):
        for change in (lambda batch: batch.pop(),
                       lambda batch: batch.reverse(),
                       lambda batch: batch[1][1].__setitem__(0, False),
                       lambda batch: batch[2][3].update(request_sha256="retry"),
                       lambda batch: batch[0][3].update(stdout="0\n"),
                       lambda batch: batch[1][2].update(work_measurement={}),
                       lambda batch: batch[1][2].update(verdict_source="cpu_time"),
                       lambda batch: batch[0][2]["cpu_accounting"].update(wait_target_ns=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.collect(change)
