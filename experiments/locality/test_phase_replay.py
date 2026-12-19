"""A later meter may reuse native references, never another arm or clock."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase

from . import phase_replay as phase
from collect import Invalid


class Phase(TestCase):
    def test_more_instructions_after_the_same_fill(self):
        # The pilot let enough repeated hits on a single page pay for
        # all the earlier writes. Reprice the whole programs, including
        # the other counters which can offset a smaller write charge.
        prices = phase.model.read_model()
        data = phase.revision.read(phase.model.HERE / "phase-steps.json.gz")
        self.assertEqual(phase.model.fingerprint(data), phase.STEP_DIGEST)
        clients = ("control", "before", "phase")
        failures = dict.fromkeys(clients, 0)
        for name, count in (("fill-compare-covered-10", 4_194_316), ("filled-hits-covered-14", 4_423_690)):
            for op in ("hot", "compute"):
                previous = dict.fromkeys(clients, 0)
                for n in (0, 1, 2, 4, 8, 12, 16, 24, 32, 48):
                    case = f"{name}-{op}-{n}"
                    binary = set()
                    for client in clients:
                        row = data.pop(f"{client}/{case}")
                        binary.add(row["sha"])
                        self.assertEqual(row["case"], case)
                        self.assertEqual(row["instructions"], count + (3 + 3 * (n << 18) if n else 0))
                        ns = phase.model.estimate_ns(phase.model.features(row), prices)
                        self.assertEqual(ns, row["ns"])
                        failures[client] += ns <= previous[client]
                        previous[client] = ns
                    self.assertEqual(len(binary), 1)
        self.assertFalse(data)
        self.assertEqual(failures, dict(control=4, before=6, phase=0))

    def test_schedule_and_prior_identity(self):
        for campaign, expected, unseen in ((phase.PHASE, 22, phase.replay.HOLDOUT),
                                           (phase.ARITHMETIC, 28, phase.replay.ARITHMETIC),
                                           (phase.FEEDBACK, 30, phase.replay.SEQUENCES |
                                            phase.replay.SUSTAINED | phase.replay.COMPLEXITY |
                                            phase.replay.THRESHOLDS | {"int_units": phase.int_units.STUDY}),
                                           (phase.ROTATION, 39, phase.replay.AFFINE | phase.replay.ACCESS |
                                            phase.SYSTEM),
                                           (phase.TRAFFIC, 45, phase.replay.TRANSFERS | phase.DISPERSION),
                                           (phase.FOOTPRINT, 49, phase.replay.ARRAYS | phase.PROBES),
                                           (phase.OVERLAP, 52, phase.replay.RECORDS | phase.CHAINS),
                                           (phase.DEPTH, 54, phase.replay.ROUTES | phase.POINTERS),
                                           (phase.CURSORS, 57, phase.replay.QUERIES),
                                           (phase.RESIDENT, 59, phase.replay.LINEAGE | phase.SUBSETS),
                                           (phase.RECURRENCE, 62, phase.replay.STRINGS | phase.TRANSITIONS),
                                           (phase.TRAVERSAL, 65, phase.replay.SEARCHES |
                                            phase.replay.WORKLOADS | phase.GUARDS),
                                           (phase.LAYOUT, 71, phase.replay.SCANS),
                                           (phase.ADDRESS, 73, phase.replay.STRUCTURES),
                                           (phase.BRANCHES, 75, phase.replay.GRIDS |
                                            phase.replay.CHALLENGES | phase.PATTERNS),
                                           (phase.WRITEBACK, 86, phase.replay.ARRANGEMENTS)):
            studies = campaign.studies()
            self.assertEqual(len(studies), expected)
            self.assertTrue(studies.keys().isdisjoint(unseen))
            for name, study in studies.items():
                sample = phase.metered(study, campaign)
                with self.subTest(name=name, client=campaign.name):
                    self.assertEqual(sample.registration, study.registration)
                    self.assertEqual(sample.clients, dict(base=phase.trial.CONTROL, plus=campaign.candidate))
                    self.assertTrue(sample.isolated_timer)
                    for cpu in phase.trial.CPUS:
                        self.assertEqual(sample.schedule(cpu), [row for row in study.schedule(cpu)
                                                                if row[1] != "native"])
        repeated = dict(phase.GROUPS, other=phase.CONTROLS)
        with self.assertRaisesRegex(Invalid, "reused"):
            replace(phase.PHASE, groups=repeated).studies()

    def test_same_program_on_a_different_clock_is_rejected(self):
        study = phase.CONTROLS["sweeps"]
        original = phase.revision.read(study.archive)
        native = [phase.references("controls", c)["sweeps"] for c in phase.trial.CPUS]
        fresh = [dict(meta=r["meta"], rows=[v for v in r["rows"] if v["arm"] != "native"]) for r in original]
        with self.assertRaises(Invalid):
            phase.join(study, fresh, native)
        prior = replace(phase.PHASE, candidate=phase.trial.BALANCED)
        result = phase.join(study, fresh, native, prior)
        self.assertEqual(result["launches"], 128)
        self.assertEqual(result["native_launches"], 256)
        baseline = study.score(original)
        for arm, rows in result["arms"].items():
            self.assertEqual(sum(rows["meter_cpu_ns"].values()), rows["cpu_ns"])
            self.assertEqual(rows["timings"], baseline["arms"][arm]["timings"])
        for key in ("kernel", "machine", "cpu", "timer", "timer_source", "model"):
            other = deepcopy(fresh)
            other[1]["meta"][key] = "another"
            with self.subTest(field=key), self.assertRaises(Invalid):
                phase.join(study, other, native, prior)
        changed = deepcopy(fresh)
        changed[0]["rows"][0]["system_us"] += 1
        with self.assertRaises(Invalid):
            phase.join(study, changed, native, prior)
        with self.assertRaises(Invalid):
            phase.join(study, fresh, native[::-1], prior)
        next(iter(native[0][1].values())).pop()
        with self.assertRaises(Invalid):
            phase.join(study, fresh, native, prior)

    def test_writeback_only_reuses_native_times_for_the_completed_development_studies(self):
        campaign = phase.WRITEBACK
        self.assertEqual(campaign.groups.keys() - campaign.fresh_native, {"development"})
        for cpu in phase.trial.CPUS:
            runs = phase.read(cpu, campaign)
            self.assertEqual(len(runs), 86)
            for key, studies in campaign.groups.items():
                for name, study in studies.items():
                    with self.subTest(cpu=cpu, name=name):
                        expected = [(case, arm) for case, arm in study.schedule(cpu)
                                    if key != "development" or arm != "native"]
                        self.assertEqual([(r["case"], r["arm"]) for r in runs[name]["rows"]], expected)

    def test_refreshed_references_require_the_complete_native_schedule(self):
        study = phase.CONTROLS["sweeps"]
        runs = phase.revision.read(study.archive)
        campaign = replace(phase.PHASE, candidate=phase.trial.BALANCED)
        combined = phase.join(study, runs, None, campaign)
        self.assertEqual((combined["launches"], combined["native_launches"]), (128, 256))
        for arm, baseline in study.score(runs)["arms"].items():
            self.assertEqual(combined["arms"][arm]["timings"], baseline["timings"])

        missing = deepcopy(runs)
        missing[0]["rows"] = [r for r in missing[0]["rows"] if r["arm"] != "native"]
        with self.assertRaises(ValueError):
            phase.join(study, missing, None, campaign)
        mismatch = deepcopy(runs)
        mismatch[1]["meta"]["kernel"] = "another"
        with self.assertRaisesRegex(Invalid, "different CPU host"):
            phase.join(study, mismatch, None, campaign)
        archived = [phase.references("controls", c)["sweeps"] for c in phase.trial.CPUS]
        with self.assertRaises(ValueError):
            phase.join(study, runs, archived, campaign)

    def test_scalar_and_packed_controls_in_the_arithmetic_replay(self):
        c = phase.ARITHMETIC
        runs = [phase.read(cpu, c) for cpu in phase.trial.CPUS]
        sample = phase.score("floating", runs, c)
        self.assertEqual(sample["candidate"], phase.trial.ARITHMETIC)
        self.assertEqual((sample["launches"], sample["native_launches"]), (256, 512))
        panel = sample["panels"]["fp_units"]
        for name, close, slow in (("base", (12, 12, 10, 12, 1), (0, 0, 0, 12, 0)),
                                  ("plus", (16, 16, 14, 10, 12), (0, 0, 0, 14, 16))):
            arm = panel["arms"][name]
            self.assertEqual(sum(arm["meter_cpu_ns"].values()), arm["cpu_ns"])
            axes = ("widths", "precision", "families", "dependencies", "operations")
            for key, hits, detected in zip(axes, close, slow, strict=True):
                axis = arm[key]
                self.assertEqual((axis["n"], axis["error"]["within"]["130"]), (16, hits))
                threshold = axis["thresholds"]["200"]
                self.assertEqual(threshold["slower"], 16 if key in axes[-2:] else 0)
                self.assertEqual(threshold["durante"]["detected"], detected)
        wrong = [dict(run, fp_units=run["forwarding"]) for run in runs]
        with self.assertRaises(Invalid):
            phase.score("floating", wrong, c)

    def test_rotation_throughput_and_prior_arithmetic(self):
        c = phase.ROTATION
        runs = [phase.read(cpu, c) for cpu in phase.trial.CPUS]
        sample = phase.score("integer", runs, c)
        self.assertEqual((sample["launches"], sample["native_launches"]), (384, 768))
        self.assertEqual(sample["candidate"], c.candidate)
        for key, expected, ratios in (("base", 0, 6), ("plus", 3, 7)):
            arm = sample["panels"]["int_units"]["arms"][key]
            self.assertEqual(sum(arm["meter_cpu_ns"].values()), arm["cpu_ns"])
            for axis, count, ordered in (("rotations", 3, expected), ("dependencies", 22, 22),
                                         ("multipliers", 12, 12), ("sizes", 32, 32)):
                pairs = [phase.replay.metrics.contrast(arm["timings"][a], arm["timings"][b])
                         for a, b in arm[axis]["pairs"]]
                result = phase.replay.metrics.first_runs(pairs, choices=True)
                clear = result["agreed_125"]
                self.assertEqual((clear["n"], clear["durante"]["both"]), (count, ordered))
                if axis == "rotations":
                    self.assertEqual(result["durante"]["worse_of_two"]["within"]["130"], ratios)
        fp = phase.score("floating", runs, c)["panels"]["fp_units"]["arms"]["plus"]
        for axis, hits in (("dependencies", 14), ("operations", 16)):
            self.assertEqual(fp[axis]["thresholds"]["200"]["durante"]["detected"], hits)

    def test_registered_sources(self):
        captures = [phase.read(cpu) for cpu in phase.trial.CPUS]
        for key, expected in (("development", (9952, 23104)), ("transfer", (2880, 5760)),
                              ("extension", (1152, 2304)), ("controls", (448, 896))):
            with self.subTest(group=key):
                data = phase.score(key, captures)
                self.assertEqual((data["launches"], data["native_launches"]), expected)
                self.assertEqual(data["candidate"], phase.trial.PHASE)
                for panel in data["panels"].values():
                    for arm in panel["arms"].values():
                        self.assertEqual(sum(arm["meter_cpu_ns"].values()), arm["cpu_ns"])
                if key == "controls":
                    controls = data["panels"]
                    for panel, axis, count, old, new in (("fanout", "bases", 12, 3, 9),
                                                          ("forwarding", "shapes", 8, 4, 8),
                                                          ("forwarding", "targets", 8, 4, 8),
                                                          ("sweeps", "layouts", 8, 0, 0),
                                                          ("sweeps", "compute", 8, 5, 2)):
                        for arm, expected_hits in (("base", old), ("plus", new)):
                            ratios = controls[panel]["arms"][arm][axis]
                            self.assertEqual((ratios["n"], ratios["error"]["within"]["130"]),
                                             (count, expected_hits))
                    for arm, detected in (("base", 0), ("plus", 4)):
                        loads = controls["forwarding"]["arms"][arm]["targets"]["thresholds"]["200"]
                        self.assertEqual((loads["slower"], loads["durante"]["detected"]), (4, detected))
                    phase_sweep = controls["sweeps"]["arms"]["plus"]
                    for cheaper, dearer in phase_sweep["layouts"]["pairs"]:
                        for cpu in range(2):
                            times = phase_sweep["timings"]
                            self.assertLess(max(times[cheaper][cpu]["estimates"]),
                                            min(times[dearer][cpu]["estimates"]))
                else:
                    base, plus = (data["aggregate"][side] for side in ("base", "plus"))
                    self.assertEqual(base["held_absolute"]["cpu"], plus["held_absolute"]["cpu"])
                    self.assertEqual(base["methods"]["cpu"], plus["methods"]["cpu"])
                    self.assertEqual(plus["repeat"]["n"], expected[0] // 4)

    def test_traffic_revisits_identical_byte_totals_and_memory_ranges(self):
        campaign = phase.TRAFFIC
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        sample = phase.score("system", runs, campaign)
        self.assertEqual((sample["launches"], sample["native_launches"]), (288, 576))
        for key in ("base", "plus"):
            buffers = sample["panels"]["buffer_ops"]["arms"][key]["timings"]
            pages = sample["panels"]["touches"]["arms"][key]["timings"]
            for cpu in range(2):
                for op in ("read", "write"):
                    short = buffers[f"buffer_ops/49152/{op}/1"][cpu]["first"]
                    bulk = buffers[f"buffer_ops/49152/{op}/256"][cpu]["first"]
                    self.assertEqual(short["load_delay_x4"], 174080 if key == "plus" else 0)
                    self.assertEqual(short["load_delay_x4"] > bulk["load_delay_x4"], key == "plus")
                    hot = pages[f"touches/262144/65536/hot/{op}"][cpu]
                    spread = pages[f"touches/262144/65536/spread/{op}"][cpu]
                    self.assertEqual(hot["work"], spread["work"])
                    self.assertEqual(min(spread["estimates"]) > 10 * max(hot["estimates"]),
                                     key == "plus" and op == "write")

    def test_footprint_recovers_pointer_writes_and_detects_dense_initialization(self):
        campaign = phase.FOOTPRINT
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        scatter = phase.score("dispersion", runs, campaign)
        tables = phase.score("transfers", runs, campaign)
        self.assertNotIn("aggregate", scatter)
        self.assertEqual((scatter["launches"], scatter["native_launches"]), (192, 384))
        self.assertEqual((tables["launches"], tables["native_launches"]), (384, 768))
        for label in ("base", "plus"):
            writes = scatter["panels"]["scatter"]["arms"][label]["timings"]
            entries = tables["panels"]["prefilled"]["arms"][label]["timings"]
            for cpu in range(2):
                for kind in ("indexed", "pointer"):
                    row = writes["scatter/16384/262144/" + kind][cpu]
                    self.assertEqual(row["first"]["load_delay_x4"], 784896 if label == "plus" else 0)
                eager = entries["rust-eager/16777216"][cpu]
                lazy = entries["rust-lazy/16777216"][cpu]
                self.assertEqual(min(lazy["estimates"]) > 3 * max(eager["estimates"]), label == "plus")

    def test_overlap_separates_lookup_delay_and_branch_outcomes(self):
        campaign = phase.OVERLAP
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        sample = phase.score("probes", runs, campaign)
        self.assertNotIn("aggregate", sample)
        self.assertEqual((sample["launches"], sample["native_launches"]), (192, 384))
        for label in ("base", "plus"):
            times = sample["panels"]["gather"]["arms"][label]["timings"]
            for cpu in range(2):
                constant, mixed = [times["gather/16384/64/shuffled/" + branch][cpu]
                                   for branch in ("constant", "mixed")]
                # Identical target addresses incur the same load delay.
                for row in (constant, mixed):
                    self.assertEqual(row["first"]["load_delay_x4"], 120982 if label == "plus" else 729234)
                self.assertEqual(min(mixed["estimates"]) > 1.50 * max(constant["estimates"]),
                                 label == "plus")
                warm = times["gather/128/64/ordered/mixed"][cpu]
                self.assertEqual(min(warm["estimates"]) > 10_000_000, label == "plus")

    def test_depth_replays_single_binary_ring_controls(self):
        campaign = phase.DEPTH
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        study = phase.score("chains", runs, campaign)
        self.assertNotIn("aggregate", study)
        self.assertEqual((study["launches"], study["native_launches"]), (256, 512))
        times = study["panels"]["chases"]["arms"]["plus"]["timings"]
        for cpu in range(2):
            for loads in (262144, 786432):
                rings = [[times[f"chases/{kib}/{loads}/{lanes}x{8 // lanes}"][cpu]
                          for lanes in (1, 2, 4, 8)] for kib in (2048, 16384)]
                for rows in rings:
                    for left, right in zip(rows, rows[1:]):
                        self.assertGreater(min(left["estimates"]), max(right["estimates"]))
                # A larger cold ring used to trigger a cheaper serial estimate.
                medium, wide = rings
                self.assertGreater(min(wide[0]["estimates"]), max(medium[0]["estimates"]))
                self.assertGreater(wide[0]["first"]["load_delay_x4"], medium[0]["first"]["load_delay_x4"])
                self.assertGreater(medium[1]["first"]["load_delay_x4"], 0)

    def test_cursors_rank_serial_and_independent_record_updates(self):
        campaign = phase.CURSORS
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        routes = phase.score("routes", runs, campaign)
        methods = routes["panels"]["pursuit"]["arms"]
        for compiler in ("gcc", "rust"):
            for size in (32768, 262144, 2097152):
                for cpu in range(2):
                    def timings(build):
                        return methods["plus"]["timings"][f"{compiler}-{build}/{size}/shuffled"][cpu]
                    serial, interleaved = timings("serial"), timings("interleaved")
                    self.assertGreater(min(serial["estimates"]), max(interleaved["estimates"]))
                    self.assertGreater(serial["first"]["load_delay_x4"],
                                       interleaved["first"]["load_delay_x4"])

        controls = phase.score("pointers", runs, campaign)
        self.assertNotIn("aggregate", controls)
        self.assertEqual((controls["launches"], controls["native_launches"]), (192, 384))
        times = controls["panels"]["spokes"]["arms"]["plus"]["timings"]
        for cpu in range(2):
            # The link count stays fixed. Changing the unroll should
            # retain the cost of a long serial dependency chain.
            short = times["spokes/16384/1/3x262152"][cpu]["estimates"]
            long = times["spokes/16384/1/24x32769"][cpu]["estimates"]
            parallel = times["spokes/16384/3/24x32769"][cpu]["estimates"]
            self.assertLess(max(short + long), 1.15 * min(short + long))
            self.assertGreater(min(long), 2 * max(parallel))

    def test_reused_records_and_stack_sentinels(self):
        campaign = phase.RESIDENT
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        sample = phase.score("queries", runs, campaign)
        times = sample["panels"]["ledger"]["arms"]["plus"]["timings"]
        for compiler in ("gcc", "rust"):
            for method in ("direct", "cached"):
                for cpu in range(2):
                    # At the same allocation size only the larger query
                    # set continually walks new scattered records.
                    prefix = f"{compiler}-{method}"
                    hot = times[f"{prefix}/16/shuffled"][cpu]
                    cold = times[f"{prefix}/65536/shuffled"][cpu]
                    self.assertGreater(min(cold["estimates"]), 4 * max(hot["estimates"]))
                    self.assertGreater(cold["first"]["load_delay_x4"],
                                       4 * hot["first"]["load_delay_x4"])

    def test_sparse_reuse_and_a_carried_selection(self):
        campaign = phase.RECURRENCE
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        controls = phase.score("subsets", runs, campaign)
        self.assertNotIn("aggregate", controls)
        subset = controls["panels"]["pockets"]["arms"]["plus"]["timings"]
        rows = phase.score("complexity", runs, campaign)["panels"]["common"]["arms"]["plus"]["timings"]
        for cpu in range(2):
            for sentinel in ("register", "stack"):
                middle = subset[f"pockets/16384/scattered/{sentinel}"][cpu]
                wide = subset[f"pockets/262144/scattered/{sentinel}"][cpu]
                self.assertLess(2 * max(middle["estimates"]), min(wide["estimates"]))
            # In this build the conditional selection can flow back
            # into the next cell even when the store is in a separate block.
            gcc = rows["gcc-row/8193"][cpu]
            rust = rows["rust-row/8193"][cpu]
            self.assertGreater(min(gcc["estimates"]), max(rust["estimates"]))
            self.assertGreater(gcc["first"]["load_delay_x4"], rust["first"]["load_delay_x4"])

    def test_layout_distinguishes_stride_even_when_the_loop_is_unrolled(self):
        campaign = phase.LAYOUT
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        controls = phase.score("guards", runs, campaign)["panels"]["columns"]["arms"]
        panels = phase.score("workloads", runs, campaign)["panels"]
        for cpu in range(2):
            times = controls["plus"]["timings"]
            key = "columns/512/{}/column/unrolled"
            packed = times[key.format("packed")][cpu]
            padded = times[key.format("padded")][cpu]
            self.assertEqual(packed["work"], padded["work"])
            self.assertGreater(min(packed["estimates"]), 3 * max(padded["estimates"]))
            dots = panels["bilinear"]["arms"]["plus"]["timings"]
            self.assertGreater(min(dots["rust-dot/512/packed"][cpu]["estimates"]),
                               2 * max(dots["rust-dot/512/padded"][cpu]["estimates"]))
            searches = panels["choices"]["arms"]["plus"]["timings"]
            narrow, wide = [searches[f"rust-search/40/{order}"][cpu] for order in ("narrow", "wide")]
            self.assertGreater(min(wide["estimates"]), 1.5 * max(narrow["estimates"]))
            self.assertGreater(wide["first"]["load_delay_x4"], narrow["first"]["load_delay_x4"])

    def test_address_replay_recovers_padding_and_dispersed_comparisons(self):
        campaign = phase.ADDRESS
        runs = [phase.read(cpu, campaign) for cpu in phase.trial.CPUS]
        controls = phase.score("guards", runs, campaign)["panels"]["columns"]["arms"]["plus"]["timings"]
        scans = phase.score("scans", runs, campaign)["panels"]
        for cpu in range(2):
            for shape in ("scalar", "unrolled"):
                packed, padded = [controls[f"columns/512/{layout}/column/{shape}"][cpu]
                                  for layout in ("packed", "padded")]
                self.assertEqual(packed["work"], padded["work"])
                self.assertGreater(min(packed["estimates"]), 1.5 * max(padded["estimates"]))
            for compiler in ("gcc", "rust"):
                columns = scans["screens"]["arms"]["plus"]["timings"]
                packed, padded = [columns[f"{compiler}-column/1024/{layout}"][cpu]
                                  for layout in ("packed", "padded")]
                self.assertGreater(min(packed["estimates"]), 1.5 * max(padded["estimates"]))
                # Conditional selection can overwrite a live index before
                # the comparison's address is reconstructed at the exit.
                searches = scans["tickets"]["arms"]["plus"]["timings"]
                close, far = [searches[f"{compiler}-search/1048576/{order}"][cpu]
                              for order in ("clustered", "dispersed")]
                self.assertGreater(min(far["estimates"]), 2 * max(close["estimates"]))
                self.assertGreater(far["first"]["load_delay_x4"], 10 * close["first"]["load_delay_x4"])

    def test_checked_walk_preserves_the_same_distance_history(self):
        arms = phase.GUARDS["barriers"].registered_score()["arms"]
        paired = arms["plus"]["timings"]
        for cpu in range(2):
            for size in (16384, 65536, 262144):
                key = f"barriers/{size}/shuffled/"
                plain = paired[key + "plain"][cpu]
                checked = paired[key + "checked"][cpu]
                # Either traversal follows the same record chain. A
                # range check must not discard its span on every hop.
                both = [*plain["estimates"], *checked["estimates"]]
                self.assertLess(max(both), 1.10 * min(both))
                self.assertGreater(checked["first"]["load_delay_x4"], 0)
            short = paired["barriers/64/shuffled/checked"][cpu]
            long = paired["barriers/262144/shuffled/checked"][cpu]
            self.assertGreater(min(long["estimates"]), 10 * max(short["estimates"]))
