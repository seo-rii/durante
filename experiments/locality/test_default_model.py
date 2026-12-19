"""Replay the frozen price vector and its diagnostic input boundary."""
import copy
import json
import unittest
from unittest import mock

from experiments.locality import default_model as m
from experiments.locality.test_fixtures import activity_v2


def direct():
    return dict(schema=1, valid=True, metric="bb_entry_app_instructions", authority="diagnostic_only",
                scope="process_tree_user_code", integrity_verified=False,
                measurement_contract=m.measurement_contract(), quality="uninterrupted", complete=True,
                process_count=1, image_count=1, rep_bytes_enabled=True, signals_observed=0,
                rep_telemetry_status="movs_stos_only", unsupported_rep_entries=0, instructions=851979,
                rep_bytes=42, rep_entries=3, rep_breakdown=dict(
                    version=1, movs_bytes=10, stos_bytes=32, movs_entries=1, stos_entries=2),
                locality=dict(version=1, serial_pairs=49, serial_far=49, parallel_pairs=63, parallel_far=0),
                activity=dict(version=1, blocks=209, branch_pairs=205, changes=0, divides=96,
                              indirect=96, excess_x4=9329, addresses=208, regions=1,
                              pressure_x128=254213))


def forwarded(engine):
    report = direct()
    del report["valid"], report["process_count"], report["image_count"]
    installation = dict(**m.RUNTIME, source_commit=m.SOURCE, client_sha256=engine["client"], launcher_sha256=engine["drrun"],
                        release_core_sha256=engine["core"], unchanged_before_after=True)
    return report | dict(engine_profile=m.PROFILE, dispatch_profile="default", client_version=1,
                         family="cpp", processes=1, images=1, installation=installation)


class Wire(unittest.TestCase):
    def test_preserve_unsigned_boundaries_and_reject_invalid_json(self):
        n = 2**64 - 1
        data = m.decode_report(b'{"n":18446744073709551615,"extra":"\\ud83d\\udc31","q":1e-999}')
        self.assertEqual(data, {"n": n, "extra": "\U0001f431", "q": 0.0})
        self.assertIs(type(data["n"]), int)
        for raw in (b'{"n":1e309}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}',
                    b'{"x":"\\ud800"}', b'{"\\udc00":null}', b'{"x":"\xff"}', b'{"x":0,"\\u0078":1}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                m.decode_report(raw)

    def test_negative_zero_cannot_turn_into_an_accepted_count(self):
        raw = json.dumps(direct()).encode().replace(b'"pressure_x128": 254213', b'"pressure_x128": -0')
        with self.assertRaisesRegex(ValueError, "activity"):
            m.report_features(m.decode_report(raw), {})


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = m.read_model()
        cls.engine = cls.model["engine"]

    def test_runtime_rejects_changed_prices_engine_and_development_band(self):
        for section, field, value in (("prices", "instructions", self.model["prices"]["instructions"] + 1),
                                      ("engine", "client", "0" * 64),
                                      ("training", "p95_error_factor_x1000", 1000)):
            candidate = copy.deepcopy(self.model)
            candidate[section][field] = value
            with self.subTest(section=section), mock.patch.object(
                    type(m.HERE), "read_bytes", return_value=json.dumps(candidate).encode()):
                with self.assertRaisesRegex(ValueError, "frozen model"):
                    m.read_model()

    def test_revised_source_and_library_must_match_as_a_pair(self):
        report = forwarded(self.engine)
        original = m.predict(report, self.model)
        for source, client in ((m.NEW_SOURCE, self.engine["client"]), (m.SOURCE, m.NEW_CLIENT),
                               (m.SOURCE, m.HOST_CLIENT), ("0" * 40, m.HOST_CLIENT),
                               ("0" * 40, m.NEW_CLIENT), (m.NEW_SOURCE, "0" * 64)):
            report["installation"].update(source_commit=source, client_sha256=client)
            with self.subTest(source=source, client=client), self.assertRaisesRegex(ValueError, "installation"):
                m.predict(report, self.model)
        report["installation"].update(source_commit=m.NEW_SOURCE, client_sha256=m.NEW_CLIENT)
        with self.assertRaisesRegex(ValueError, "REP locality"):
            m.predict(report, self.model)
        report["rep_locality"] = dict(dict.fromkeys(m.native.REP_LOCALITY, 0), version=1)
        with self.assertRaisesRegex(ValueError, "activity"):
            m.predict(report, self.model)
        report["activity"].update(version=2, write_evictions=0, overlapped_divides=0, bounded_hops=0, load_delay_x4=0, periodic_changes=0)
        for client in (m.NEW_CLIENT, m.HOST_CLIENT):
            report["installation"]["client_sha256"] = client
            with self.subTest(client=client):
                self.assertEqual(m.predict(report, self.model), original | dict(rep_locality_available=True))
        report["installation"]["release_core_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "installation"):
            m.predict(report, self.model)

    def test_v15r1_pins_profile_source_library_and_replay_runtime_together(self):
        report = forwarded(self.engine)
        expected = m.predict(report, self.model) | dict(rep_locality_available=True)
        report["engine_profile"] = "dynamorio-11.3-durante-v15r1-vm32m"
        receipt = report["installation"]
        receipt.update(source_commit="cd71462ab02c2a8e50475dce5c98bd3a624fe526",
                       release_core_sha256="ce086de134cab6a52a80bceb1271eee53f602f61d64b5671112a84a1790e56dc",
                       runtime_code_replay_patch_sha256="f4a67909125264d21545b0c47bd0bd02c393b54e2e0b46b104630ad65b25918b")
        report["activity"].update(activity_v2())
        report["rep_locality"] = dict(dict.fromkeys(m.native.REP_LOCALITY, 0), version=1)
        for client in ("8287dcfe51e017fc442cf0bfcccdd0020500d9c40557726ece1102cd72f90ecf",
                       "48fafa69c4334a556915abe74ff5402af8a50da3bb2cb776993c3d40a5bb1417"):
            receipt["client_sha256"] = client
            with self.subTest(client=client):
                self.assertEqual(m.predict(report, self.model), expected)
        for changed in (dict(source_commit=m.NEW_SOURCE), dict(client_sha256=m.NEW_CLIENT),
                        dict(client_sha256=m.HOST_CLIENT), dict(release_core_sha256=self.engine["core"]),
                        dict(runtime_code_replay_patch_sha256=m.RUNTIME["runtime_code_replay_patch_sha256"]),
                        dict(unchanged_before_after=1), dict(extra=0)):
            with self.subTest(fields=changed), self.assertRaisesRegex(ValueError, "installation"):
                m.predict(report | dict(installation=receipt | changed), self.model)
        for wrong in (report | dict(engine_profile=m.PROFILE),
                      report | dict(installation=forwarded(self.engine)["installation"]),
                      report | dict(activity=direct()["activity"]),
                      {key: value for key, value in report.items() if key != "rep_locality"}):
            with self.assertRaises(ValueError):
                m.predict(wrong, self.model)

    def test_periodic_subset_is_discounted_once_in_both_terms(self):
        raw = direct()
        raw["activity"].update(activity_v2(periodic_changes=39), changes=83)
        old = direct()
        old["activity"]["changes"] = 44
        expected = m.predict(old, self.model)
        self.assertEqual(m.predict(raw, self.model), expected)
        self.assertEqual(m.report_features(raw, self.engine),
                         m.report_features(old, self.engine) | dict(periodic_changes=39, write_evictions=0, overlapped_divides=0, bounded_hops=0, load_delay_x4=0))
        self.assertEqual(m.native.activity(raw["activity"])["changes"], 83)
        self.assertEqual(raw["activity"]["changes"], 83)
        raw["activity"]["periodic_changes"] = 83
        self.assertEqual(m.predict(raw, self.model), m.predict(direct(), self.model))
        raw = forwarded(self.engine)
        raw["activity"].update(version=2, write_evictions=0, overlapped_divides=0, bounded_hops=0, load_delay_x4=0, periodic_changes=0)
        with self.assertRaisesRegex(ValueError, "activity"):
            m.predict(raw, self.model)

    def test_support_includes_the_units_charged_at_each_shared_price(self):
        raw = direct()
        model = copy.deepcopy(self.model)
        model["training"]["maxima"].update(regions=1, pressure_x128=raw["activity"]["pressure_x128"])
        self.assertEqual(m.predict(raw, model)["outside_training_support"], [])
        raw["activity"].update(activity_v2(write_evictions=1, load_delay_x4=1))
        self.assertEqual(m.predict(raw, model)["outside_training_support"], ["regions", "pressure_x128"])

    def test_write_evictions_only_pay_the_region_price(self):
        raw = direct()
        base = m.report_features(raw, self.engine)
        raw["activity"].update(activity_v2(write_evictions=1))
        work = m.report_features(raw, self.engine)
        self.assertEqual(work, base | dict(periodic_changes=0, write_evictions=1, overlapped_divides=0, bounded_hops=0, load_delay_x4=0))
        ticks = sum(base[k] * price for k, price in self.model["prices"].items())
        expected = (ticks + self.model["prices"]["regions"] + m.TICKS - 1) // m.TICKS
        self.assertEqual(m.estimate_ns(work, self.model), expected)
        issue = {"prices": {"instructions": 3}}
        self.assertEqual(m.estimate_ns(work, issue), m.estimate_ns(base, issue))

    def test_load_delay_converts_to_pressure_units_once_before_rounding(self):
        for delay in (1, 2048, 2048 * direct()["activity"]["blocks"]):
            raw = direct()
            raw["activity"].update(activity_v2(load_delay_x4=delay))
            base = m.report_features(direct(), self.engine)
            work = m.report_features(raw, self.engine)
            self.assertEqual(work, base | dict(periodic_changes=0, write_evictions=0, overlapped_divides=0, bounded_hops=0, load_delay_x4=delay))
            base["pressure_x128"] += 32 * delay
            self.assertEqual(m.estimate_ns(work, self.model), m.estimate_ns(base, self.model))
            issue = {"prices": {"instructions": 3}}
            self.assertEqual(m.estimate_ns(work, issue), m.estimate_ns(base, issue))

    def test_divide_overlap_never_changes_the_raw_observation(self):
        for covered in (0, 1, 95, 96):
            raw = direct()
            raw["activity"].update(activity_v2(overlapped_divides=covered))
            equivalent = direct()
            equivalent["activity"]["divides"] -= covered
            self.assertEqual(m.predict(raw, self.model), m.predict(equivalent, self.model))
            self.assertEqual(m.native.activity(raw["activity"])["divides"], 96)
            self.assertEqual(raw["activity"]["overlapped_divides"], covered)

    def test_bounded_hops_preserve_all_pairs_and_only_reduce_serial_area(self):
        for hops in (0, 1, 48, 49):
            raw = direct()
            raw["activity"].update(activity_v2(bounded_hops=hops))
            raw["locality"]["parallel_far"] = 11
            before = copy.deepcopy(raw)
            work = m.report_features(raw, self.engine)
            self.assertEqual(raw, before)
            self.assertEqual(work["serial_pairs"], 49)
            self.assertEqual(work["serial_far"], 49)
            self.assertEqual(work["bounded_hops"], hops)
            for cap in (256, 4096):
                # The fixture has one region. Neither parallel counts
                # nor base pair prices participate in the discount.
                self.assertEqual(work[f"serial_far_regions_{cap}"], 49 - hops)
                self.assertEqual(work[f"parallel_far_regions_{cap}"], 11)
            equivalent = direct()
            equivalent["locality"].update(serial_far=49 - hops, parallel_far=11)
            self.assertEqual(m.predict(raw, self.model), m.predict(equivalent, self.model))

    def test_reject_unknown_missing_or_excess_v2_observations(self):
        bounds = dict(periodic_changes=3, write_evictions=1, load_delay_x4=209 * 2048,
                      overlapped_divides=96, bounded_hops=49)
        fields = dict.fromkeys(bounds, 0)
        invalid = [dict(version=2), dict(fields, version=3)]
        for key, bound in bounds.items():
            invalid.append({key: 0})
            missing = dict(fields, version=2)
            del missing[key]
            invalid.append(missing)
            for value in (None, -1, False, 1.0, bound + 1, 1 << 64):
                invalid.append(dict(fields, version=2, **{key: value}))
        for item in invalid:
            raw = direct()
            raw["activity"].update(changes=3, **item)
            with self.subTest(fields=item), self.assertRaisesRegex(ValueError, "activity"):
                m.predict(raw, self.model)
        sample = dict(dict.fromkeys(m.native.EARLY_ACTIVITY, 0), version=2, periodic_changes=0)
        with self.assertRaisesRegex(ValueError, "activity"):
            m.native.activity(sample, early=True)

    def test_rep_entries_count_instructions_even_for_empty_requests(self):
        for row in (direct(), forwarded(self.engine)):
            # The zero-length entries carry no bytes. MOVS and STOS must
            # still fit together within the instruction count.
            n = row["instructions"]
            rep = row["rep_breakdown"]
            row.update(rep_bytes=0, rep_entries=n)
            rep.update(movs_bytes=0, stos_bytes=0, movs_entries=n - 1, stos_entries=1)
            m.predict(row, self.model)
            row["rep_entries"] += 1
            rep["stos_entries"] += 1
            with self.assertRaisesRegex(ValueError, "REP entries"):
                m.predict(row, self.model)

    def test_rep_spans_match_single_and_multiple_entry_bounds(self):
        def report(op, total, count, wide, stream):
            row = forwarded(self.engine)
            row["installation"].update(source_commit=m.NEW_SOURCE, client_sha256=m.NEW_CLIENT)
            row["activity"].update(activity_v2())
            row.update(rep_bytes=total, rep_entries=count)
            rep = row["rep_breakdown"] = dict(dict.fromkeys(m.REP_BREAKDOWN_FIELDS, 0), version=1)
            rep[op + "_bytes"], rep[op + "_entries"] = total, count
            spans = row["rep_locality"] = dict(dict.fromkeys(m.native.REP_LOCALITY, 0), version=1)
            spans[op + "_wide_bytes"], spans[op + "_stream_bytes"] = wide, stream
            return row

        small, large = 1 << 20, 16 << 20
        for op in ("movs", "stos"):
            for total, wide, stream in ((0, 0, 0), (small, 0, 0), (small + 1, small + 1, 0),
                                        (large, large, 0), (large + 1, large + 1, large + 1)):
                row = report(op, total, 1, wide, stream)
                self.assertTrue(m.predict(row, self.model)["installation_matched"])
            # Per operation, one small transfer can stay entirely unmarked.
            # The other transfer must include the excess over two spans.
            for size, wide, stream in ((small, small + 1, 0), (large, 2 * large + 1, large + 1)):
                row = report(op, 2 * size + 1, 2, wide, stream)
                self.assertTrue(m.predict(row, self.model)["rep_locality_available"])
                key = "_wide_bytes" if size == small else "_stream_bytes"
                row["rep_locality"][op + key] -= 1
                with self.subTest(op=op, span=size), self.assertRaises(ValueError):
                    m.predict(row, self.model)
            # A span crossing counts the entire triggering request even
            # when the combined size fits in two spans. The other request
            # can contribute at most one span of unmarked bytes.
            for limit in (small, large):
                key = "_wide_bytes" if limit == small else "_stream_bytes"
                for covered in (0, limit):
                    row = report(op, 2 * limit, 2, covered if limit == small else 2 * limit,
                                 covered if limit == large else 0)
                    with self.subTest(op=op, limit=limit, covered=covered):
                        self.assertTrue(m.predict(row, self.model)["rep_locality_available"])
                row["rep_locality"][op + key] = limit - 1
                full = report(op, limit, 2, limit, limit if limit == large else 0)
                for bad in (row, full):
                    with self.subTest(op=op, limit=limit, counts=bad["rep_locality"]), self.assertRaises(ValueError):
                        m.predict(bad, self.model)
            # Two short requests can be far apart. The first goes
            # unmarked and the second can count at both thresholds.
            self.assertTrue(m.predict(report(op, 2, 2, 1, 1), self.model)["rep_locality_available"])
            for total, wide, stream in ((small, 1, 0), (large, large, 1), (large, large - 1, 0),
                                        (4 * large, 0, 0), (4 * large, 4 * large, 4 * large - 1)):
                with self.subTest(op=op, total=total, wide=wide, stream=stream), self.assertRaises(ValueError):
                    m.predict(report(op, total, 1, wide, stream), self.model, limit_ms=6)

    def test_rep_motion_requires_complete_and_nested_partitions(self):
        raw = direct()
        raw["rep_bytes"] = 3 << 25
        raw["rep_breakdown"].update(movs_bytes=2 << 25, stos_bytes=1 << 25)
        empty = dict(dict.fromkeys(m.native.REP_LOCALITY, 0), version=1)
        full = dict(version=1, movs_wide_bytes=2 << 25, movs_stream_bytes=2 << 25,
                    stos_wide_bytes=1 << 25, stos_stream_bytes=1 << 25)
        self.assertFalse(m.predict(raw, self.model)["rep_locality_available"])
        # Repeat a 1 MiB span at the same addresses for a hot transfer.
        # A single 64 MiB MOVS request cannot have zero wide bytes.
        repeated = dict(raw, rep_entries=96,
                        rep_breakdown=dict(raw["rep_breakdown"], movs_entries=64, stos_entries=32))
        hot = m.predict(repeated | dict(rep_locality=empty), self.model)
        single = dict(raw, rep_entries=2, rep_breakdown=dict(raw["rep_breakdown"], stos_entries=1))
        stream = m.predict(single | dict(rep_locality=full), self.model)
        self.assertTrue(hot["rep_locality_available"])
        self.assertFalse(hot["priced_from_rep_prior"])
        self.assertEqual(set(stream["priced_from_rep_prior"]),
                         {"movs_wide_bytes", "movs_stream_bytes", "stos_stream_bytes"})
        self.assertGreater(stream["estimated_cpu_ns"], hot["estimated_cpu_ns"])
        charge = self.model["rep_prices"]
        prices = self.model["prices"]
        self.assertEqual(prices["movs_bytes"] + charge["movs_wide_bytes"], 2 * prices["stos_bytes"])
        self.assertEqual(charge["movs_stream_bytes"], 2 * prices["stos_bytes"])
        self.assertEqual(charge["stos_stream_bytes"], prices["stos_bytes"])
        for k, value in full.items():
            for wrong in (dict(full, **{k: value + 1}), dict(full, **{k: True}),
                          {key: val for key, val in full.items() if key != k}):
                with self.subTest(field=k), self.assertRaises(ValueError):
                    m.predict(raw | dict(rep_locality=wrong), self.model)
        for op in ("movs", "stos"):
            with self.assertRaises(ValueError):
                m.predict(raw | dict(rep_locality=empty | {op + "_stream_bytes": 1}), self.model)
        with self.assertRaises(ValueError):
            m.predict(raw | dict(Rep_locality=full), self.model)
        with self.assertRaises(ValueError):
            m.predict(forwarded(self.engine) | dict(rep_locality=empty), self.model)

    def test_archive_and_report_keep_exact_rep_entries(self):
        raw = direct()
        raw["rep_locality"] = dict(dict.fromkeys(m.native.REP_LOCALITY, 0), version=1)
        counts = raw["rep_breakdown"]
        row = dict(arm="v15", cpu_ns=1, wall_ns=2, instructions=raw["instructions"],
                   activity=raw["activity"], locality=raw["locality"], rep_locality=raw["rep_locality"],
                   **{k: v for k, v in counts.items() if k != "version"})
        self.assertEqual(m.features(row), m.report_features(raw, self.engine))
        before = m.predict(raw, self.model)
        self.assertEqual(before["rep_entries_without_setup_price"], dict(movs_entries=1, stos_entries=2))
        other = dict(raw, rep_entries=100002, rep_breakdown=dict(counts, movs_entries=100000))
        self.assertEqual(m.predict(other, self.model), dict(
            before, rep_entries_without_setup_price=dict(movs_entries=100000, stos_entries=2)))
        for key in m.native.REP_ENTRIES:
            for bad in (True, None, -1, 1 << 64):
                with self.assertRaises(ValueError):
                    m.features(row | {key: bad})
            with self.assertRaises(ValueError):
                m.features({k: v for k, v in row.items() if k != key})
        for bad in (dict(movs_bytes=1, movs_entries=0), dict(stos_bytes=1, stos_entries=0),
                    dict(movs_entries=(1 << 64) - 1, stos_entries=1)):
            with self.assertRaises(ValueError):
                m.features(row | bad)
        legacy = {k: v for k, v in row.items() if k not in m.native.REP_FIELDS}
        self.assertTrue(set(m.native.REP_ENTRIES).isdisjoint(m.features(legacy)))

    def test_equal_work_same_price(self):
        data = direct()
        other = forwarded(self.engine)
        result = m.predict(data, self.model)
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertFalse(result["installation_matched"])
        self.assertEqual(result["outside_training_support"], [])
        self.assertEqual(result["priced_from_controls_only"], ["parallel_pairs"])
        self.assertTrue(m.predict(other, self.model)["installation_matched"])
        for r in (other, other | dict(family="native", problem="unseen", wall_ns=10**17,
                                     cpu_ns=1, time_limit=5, language="RUST2024")):
            self.assertEqual(m.predict(r, self.model)["estimated_cpu_ns"], result["estimated_cpu_ns"])
        other["locality"]["parallel_far"] = 1
        self.assertEqual(m.predict(other, self.model)["priced_from_controls_only"],
                         ["parallel_pairs", "parallel_far_regions_256", "parallel_far_regions_4096"])
        other["instructions"] = self.model["training"]["maxima"]["instructions"] + 1
        self.assertEqual(m.predict(other, self.model)["outside_training_support"], ["instructions"])

    def test_serial_region_term_is_bounded_by_both_inputs(self):
        raw = direct()
        for far, regions in ((0, 4), (2, 0), (23, 17), (49, 60)):
            raw["locality"]["serial_far"] = far
            raw["activity"]["regions"] = regions
            f = m.report_features(raw, self.engine)
            self.assertEqual(f["serial_far_region_min"], min(far, regions))
            self.assertEqual(f["serial_pairs"], 49)
            self.assertEqual(f["parallel_pairs"], 63)

    def test_far_cost_is_monotone_and_saturates_per_hop(self):
        data = m.report_features(direct(), self.engine)
        for lane in ("serial", "parallel"):
            data.update(serial_far=0, parallel_far=0)
            for hops in (0, 1, 3):
                data[lane + "_far"] = hops
                last = -1
                for regions in (0, 1, 255, 256, 257, 4095, 4096, 4097, 2**64 - 1):
                    costs = m.terms(data | dict(regions=regions))
                    for key, (far, cap) in m.AREA.items():
                        self.assertEqual(costs[key], data[far] * min(regions, cap))
                    price = sum(self.model["prices"][k] * costs[k] for k in m.AREA)
                    self.assertGreaterEqual(price, last)
                    if regions > 4096:
                        self.assertEqual(price, last)
                    last = price

    def test_initial_fill_is_monotone_and_saturates(self):
        data = m.report_features(direct(), self.engine)
        previous = -1
        for count in (0, 1, 1023, 1024, 1025, 4096, 2**64 - 1):
            data.update(instructions=max(data["instructions"], count),
                        blocks=max(data["blocks"], count),
                        addresses=max(data["addresses"], count), regions=count)
            evaluated = m.terms(data)
            fill = evaluated["region_fill_x1024"]
            self.assertIs(type(fill), int)
            self.assertLess(fill, 1024**2)
            self.assertLessEqual(fill, 1024 * count)
            if count == 1024:
                self.assertEqual(fill, 1024**2 // 2)
            cost = m.estimate_ns(evaluated, self.model)
            self.assertGreaterEqual(cost, previous)
            previous = cost

    def test_bounded_interaction_needs_both_events(self):
        data = m.report_features(direct(), self.engine)
        for changes, excess in ((0, 33), (17, 0), (5, 7), (13, 8)):
            terms = m.terms(dict(data, changes=changes, excess_x4=excess))
            self.assertEqual(terms["change_excess_min"], min(changes, excess))

    def test_chain_pairs_require_distinct_sampled_entries(self):
        raw = direct()
        blocks = raw["activity"]["blocks"]
        raw["locality"]["parallel_pairs"] = blocks - raw["locality"]["serial_pairs"]
        m.predict(raw, self.model)
        with self.assertRaisesRegex(ValueError, "inconsistent samples"):
            m.predict(dict(raw, instructions=blocks - 1), self.model)
        raw["locality"]["parallel_pairs"] += 1
        with self.assertRaisesRegex(ValueError, "inconsistent samples"):
            m.predict(raw, self.model)

    def test_ineligible_measurements(self):
        r = direct()
        for key in r:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                m.predict({k: v for k, v in r.items() if k != key}, self.model)
        for key, bad in (("valid", False), ("valid", 1), ("complete", False), ("schema", True),
                         ("quality", "signals_observed"), ("signals_observed", 1), ("integrity_verified", True),
                         ("reason", "budget_exceeded"), ("scope", "thread"), ("process_count", 2),
                         ("image_count", 0), ("rep_telemetry_status", "partial"), ("rep_bytes_enabled", False),
                         ("unsupported_rep_entries", 1), ("rep_entries", 4), ("rep_bytes", 43),
                         ("instructions", False), ("instructions", 2**64), ("locality", None),
                         ("activity", {}), ("latency_bound", {}), ("memory_operand_bytes", {}),
                         ("meter_protection", {"version": 1}), ("meter_protection_requested", True),
                         ("target_libc_attested", True),
                         ("cpuid_profile", "x86-64-v2"), ("disallowed_cpu_features", ["simd"]),
                         ("runtime_determinism", "v1"), ("authority", "trusted")):
            with self.subTest(field=key, value=bad), self.assertRaises(ValueError):
                m.predict(r | {key: bad}, self.model)
        for key, part in (("rep_breakdown", {"version": True}), ("rep_breakdown", {"stos_entries": 2.}),
                          ("rep_breakdown", {"movs_entries": 0, "stos_entries": 3}),
                          ("measurement_contract", {"trusted_verdict_eligible": 0}),
                          ("measurement_contract", {"version": 1.0}),
                          ("measurement_contract", {"version": True}),
                         ("locality", {"serial_pairs": 48}), ("activity", {"changes": 206}),
                         ("activity", {"pressure_x128": 2048 * r["activity"]["blocks"] + 1})):
            with self.subTest(field=key, value=part), self.assertRaises(ValueError):
                m.predict(r | {key: r[key] | part}, self.model)
        with self.assertRaises(ValueError):
            json.loads('{"instructions":1,"instructions":2}', object_pairs_hook=m.unique)
        del r["activity"]["pressure_x128"]
        with self.assertRaisesRegex(ValueError, "activity"):
            m.predict(r, self.model)

    def test_aonohako_compatibility(self):
        r = forwarded(self.engine)
        for key in ("meter_protection", "Meter_Protection", "meter_protection_version",
                    "meter_protection_requested", "vector", "Vector"):
            for payload in (direct(), r, dict(exit_code=0, work_measurement=r)):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    m.predict(payload | {key: None}, self.model)
        for key, bad in (("engine_profile", "v14"), ("family", "cpython"), ("client_version", 2),
                         ("dispatch_profile", "custom"), ("images", 0), ("processes", False),
                         ("installation", None)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                m.predict(r | {key: bad}, self.model)
        for key in r["installation"]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                m.predict(r | {"installation": r["installation"] | {key: False}}, self.model)

    def test_cli_and_worker_envelopes(self):
        a = direct()
        run = dict(schema=1, authority="diagnostic_only", integrity_verified=False, measurement=a,
                   measurement_contract=m.measurement_contract(),
                   execution=dict(state="complete", cleanup_complete=True, exit_code=0))
        b = forwarded(self.engine)
        worker = dict(work_measurement=b, exit_code=0)
        done = dict(state="complete", authority="diagnostic_only")
        self.assertEqual(m.predict(run, self.model), m.predict(a, self.model))
        self.assertEqual(m.predict(worker, self.model), m.predict(b, self.model))
        self.assertEqual(m.predict(worker | dict(work_measurement_execution=done), self.model),
                         m.predict(b, self.model))
        for bad in (worker | run, worker | dict(exit_code=1), run | dict(execution=None),
                    run | dict(meter_protection_requested=True), run | dict(meter_protection={"version": 1}),
                    run | dict(cpuid_profile="x86-64-v2"), run | dict(disallowed_cpu_features=["simd"]),
                    run | dict(latency_bound_version=1), run | dict(memory_operand_bytes_version=1),
                    run | dict(Latency_bound_version=1),
                    worker | dict(work_measurement_execution=done | dict(state="budget_exceeded")),
                    run | dict(execution=run["execution"] | dict(cleanup_complete=False)),
                    run | dict(execution=run["execution"] | dict(records_cleanup_complete=False)),
                    run | dict(execution=run["execution"] | dict(signal=11)),
                    run | dict(execution=run["execution"] | dict(cancel_signal=15)),
                    run | dict(execution=run["execution"] | dict(exit_code=1)),
                    run | dict(execution=run["execution"] | dict(state="timeout"))):
            with self.assertRaises(ValueError):
                m.predict(bad, self.model)

    def test_only_one_layer_can_describe_the_execution(self):
        report = forwarded(self.engine)
        cli = dict(schema=1, authority="diagnostic_only", integrity_verified=False, measurement=direct(),
                   measurement_contract=m.measurement_contract(),
                   execution=dict(state="complete", cleanup_complete=True, exit_code=0))
        worker = dict(work_measurement=report, status="Accepted", exit_code=0)
        block = dict(version=1, authority="diagnostic_only", state="complete",
                     output_check="native_output", report=report)
        replay = dict(work_measurement_observation=block, status="Accepted", exit_code=0, verdict_source="stdout")
        for field, value in (("status", "Runtime Error"), ("exit_code", 1), ("verdict_source", "cpu_time"),
                             ("execution", {"state": "cancelled"}), ("work_measurement_execution", {}),
                             ("work_budget", {}), ("measurement", {}), ("work_measurement", {}),
                             ("Work_measurementS", []), ("work_measurement_shadow", {})):
            nested = report | {field: value}
            for obj in (direct() | {field: value}, dict(cli, measurement=direct() | {field: value}),
                        dict(worker, work_measurement=nested),
                        dict(replay, work_measurement_observation=dict(block, report=nested))):
                with self.subTest(field=field, outer=list(obj)), self.assertRaises(ValueError):
                    m.predict(obj, self.model)
        for obj in (dict(cli, status="Runtime Error"), dict(cli, exit_code=1), dict(cli, Verdict_source="cpu_time"),
                    dict(worker, work_measurements=[]), dict(worker, WORK_MEASUREMENT_CONFIRMATION={}),
                    dict(worker, work_measurement_judgment={})):
            with self.subTest(outer=list(obj)), self.assertRaises(ValueError):
                m.predict(obj, self.model)

    def test_request_and_report_must_agree_even_within_one_family(self):
        for family, first, second in (("cpp", "CPP20", "C17"), ("native", "RUST2024", "PASCAL")):
            report = dict(forwarded(self.engine), family=family, language=first)
            worker = dict(work_measurement=report, lang=first, exit_code=0)
            block = dict(version=1, authority="diagnostic_only", state="complete",
                         output_check="native_output", report=report)
            replay = dict(work_measurement_observation=block, lang=first, exit_code=0, status="Accepted",
                          verdict_source="stdout")
            for obj in (worker, replay):
                self.assertEqual(m.predict(obj, self.model), m.predict(report, self.model))
                with self.subTest(family=family, outer=list(obj)), self.assertRaises(ValueError):
                    m.predict(dict(obj, lang=second), self.model)

    def test_one_ordinary_replay_uses_only_the_contestant_report(self):
        report = forwarded(self.engine)
        baseline = m.predict(report, self.model)
        block = dict(version=1, authority="diagnostic_only", state="complete",
                     output_check="native_output", report=report)
        for verdict in ("Accepted", "Wrong Answer"):
            for source in ("stdout", "file_output", "spj"):
                run = dict(work_measurement_observation=block, exit_code=0, status=verdict,
                           verdict_source=source, cpu_time_ns=1234567, wall_time_ms=9)
                self.assertEqual(m.predict(run, self.model), baseline)
        replay = block | dict(output_check="expected_output", stdin_sha256="a9" * 32)
        for source in ("cpu_time", "cpu_time_cgroup", "cpu_time_final", "cpu_time_cgroup_final"):
            run = dict(work_measurement_observation=replay, status="Time Limit Exceeded",
                       verdict_source=source, cpu_time_ns=123456789)
            self.assertEqual(m.predict(run, self.model), baseline)

    def test_observation_requires_complete_unambiguous_output_evidence(self):
        report = forwarded(self.engine)
        block = dict(version=1, authority="diagnostic_only", state="complete",
                     output_check="native_output", report=report)
        run = dict(work_measurement_observation=block, status="Accepted", verdict_source="stdout", exit_code=0)
        for key, value in (("version", True), ("version", 2), ("authority", "official"),
                           ("state", "unavailable"), ("reason", "failed"), ("steps", []),
                           ("output_check", "expected_output"), ("stdin_sha256", "AA" * 32),
                           ("stdin_sha256", "0" * 63), ("report", direct()), ("report", None),
                           ("report", report | dict(cpuid_profile="fixed")), ("Report", report)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.predict(run | dict(work_measurement_observation=block | {key: value}), self.model)
        for patch in (dict(status="Runtime Error"), dict(exit_code=1), dict(Exit_code=0),
                      dict(lang="RUST2024"), dict(verdict_source="cpu_time"), dict(work_measurement=report),
                      dict(measurement=direct()), dict(work_measurement_execution={}), dict(work_measurements=[]),
                      dict(work_measurement_judgment={}), dict(work_measurement_shadow={}),
                      dict(Work_Measurement_Observation=block), dict(work_measurement_confirmation={}),
                      dict(status="Time Limit Exceeded", verdict_source="cpu_time"),
                      dict(status="Time Limit Exceeded", verdict_source="wall_time",
                           work_measurement_observation=block | dict(output_check="expected_output"))):
            with self.subTest(keys=list(patch)), self.assertRaises(ValueError):
                m.predict(run | patch, self.model)

    def test_observation_checks_present_cpu_fields_without_requiring_them(self):
        report = forwarded(self.engine)
        block = dict(version=1, authority="diagnostic_only", state="complete",
                     output_check="expected_output", report=report)
        stopped = dict(status="Time Limit Exceeded", verdict_source="cpu_time_final",
                       work_measurement_observation=block)
        completed = dict(status="Accepted", verdict_source="stdout", exit_code=0,
                         work_measurement_observation=block | dict(output_check="native_output"))
        # A simulation deadline is independent of the native request limit.
        expected = m.predict(report, self.model, limit_ms=10)
        for fields in ({}, dict(cpu_time_ns=1_000_001), dict(cpu_time_ms=2),
                       dict(cpu_time_ns=1_000_001, cpu_time_ms=2)):
            self.assertEqual(m.predict(stopped | fields, self.model, limit_ms=10), expected)
        self.assertEqual(m.predict(completed | dict(cpu_time_ns=1_000_000, cpu_time_ms=1),
                                   self.model, limit_ms=10), expected)
        for fields in (dict(cpu_time_ms=1), dict(cpu_time_ns=1_000_000),
                       dict(cpu_time_ns=1_000_000, cpu_time_ms=1)):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                m.predict(stopped | fields, self.model)
        for run in (stopped, completed):
            for fields in (dict(cpu_time_ns=2_000_001, cpu_time_ms=2), dict(cpu_time_ns=False),
                           dict(cpu_time_ms=2.0), dict(CPU_TIME_NS=1234)):
                with self.subTest(status=run["status"], fields=fields), self.assertRaises(ValueError):
                    m.predict(run | fields, self.model)

    def test_ordinary_worker_time_can_be_omitted_but_must_agree_if_present(self):
        work = forwarded(self.engine)
        run = dict(status="Accepted", verdict_source="stdout", exit_code=0, work_measurement=work)
        expected = m._simulate(run, self.model, 10)
        for patch in (dict(cpu_time_ns=0, cpu_time_ms=0), dict(cpu_time_ms=10), dict(cpu_time_ns=10_000_001),
                      dict(cpu_time_ns=10_000_000, cpu_time_ms=10), dict(cpu_time_ns=10_000_001, cpu_time_ms=11)):
            with self.subTest(patch=patch):
                self.assertEqual(m._simulate(run | patch, self.model, 10), expected)
        for patch in (dict(cpu_time_ns=10_000_001, cpu_time_ms=10), dict(cpu_time_ns=10_000_000, cpu_time_ms=11),
                      dict(cpu_time_ns=False), dict(cpu_time_ms=-1), dict(cpu_time_ns=2.0), dict(Cpu_Time_Ms=10)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                m._simulate(run | patch, self.model, 10)

    def test_short_case_sampling_applies_only_to_the_native_primary(self):
        work = forwarded(self.engine)
        fields = dict(status="Accepted", verdict_source="stdout", exit_code=0, cpu_time_ms=2, cpu_time_ns=2_000_000)
        sampling = dict(method="short-case-median-v1", selected_sample=2,
                        samples=[dict(status="Accepted", cpu_time_ms=t, cpu_time_ns=t * 1_000_000)
                                 for t in (1, 2, 3)])
        for field in ("cpu_time_sampling", "CPU_Time_Sampling"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.predict(fields | {"work_measurement": work, field: sampling}, self.model)

        block = dict(version=1, authority="diagnostic_only", state="complete", output_check="native_output",
                     report=work)
        native = dict(fields, work_measurement_observation=block)
        self.assertEqual(m.predict(dict(native, cpu_time_sampling=sampling), self.model), m.predict(native, self.model))

    def test_multi_role_results_cannot_supply_one_batch_verdict(self):
        work = forwarded(self.engine)
        fields = dict(status="Accepted", verdict_source="stdout", exit_code=0)
        block = dict(version=1, authority="diagnostic_only", state="complete", output_check="native_output",
                     report=work)
        timeout = dict(status="Time Limit Exceeded", verdict_source="cpu_time", cpu_time_ms=11,
                       work_measurement_observation=dict(block, output_check="expected_output"))
        receipt = dict(state="complete", authority="diagnostic_only", output_matches=True,
                       termination_source="stdout")
        diagnostic = dict(work_measurement=work, work_measurement_execution=receipt, exit_code=0)
        for run in (dict(fields, work_measurement=work), dict(fields, work_measurement_observation=block),
                    timeout, diagnostic):
            for roles in (None, []):
                empty = dict(run, started_participants=0, steps=[], match=None, communication_cpu_by_role=roles)
                self.assertEqual(m._simulate(empty, self.model, 10), m._simulate(run, self.model, 10))
            for patch in (dict(steps=[{"id": "contestant"}]), dict(match={}), dict(started_participants=1),
                          dict(Steps=[{}]), dict(started_participants=False),
                          dict(communication_cpu_by_role=[{"role": "contestant", "cpu_time_ms": 1}]),
                          dict(communication_cpu_by_role=False), dict(Communication_CPU_by_role=[])):
                with self.subTest(status=run.get("status"), patch=patch), self.assertRaises(ValueError):
                    m._simulate(run | patch, self.model, 10)

    def test_worker_outcome_must_agree_with_completion(self):
        work = forwarded(self.engine)
        normal = dict(work_measurement=work, exit_code=0, status="Accepted", verdict_source="stdout")
        complete = dict(state="complete", authority="diagnostic_only", output_matches=False,
                        termination_source="file_output")
        diagnostic = dict(normal, status="Container Initialization Failed", verdict_source="durante_complete",
                          work_measurement_execution=complete)
        for row in (normal, dict(normal, status="Wrong Answer", verdict_source="spj"),
                    dict(normal, verdict_source="entry_state"), diagnostic):
            self.assertEqual(m.predict(row, self.model), m.predict(work, self.model))
        for row in (dict(normal, status="Time Limit Exceeded"), dict(normal, status="Runtime Error"),
                    dict(normal, verdict_source="cpu_time_final"), dict(normal, status=None),
                    dict(diagnostic, status="Accepted"), dict(diagnostic, verdict_source="durante_cancelled"),
                    dict(diagnostic, work_measurement_execution=dict(complete, termination_source="request_context")),
                    dict(diagnostic, work_measurement_execution=dict(complete, output_matches=1)),
                    dict(diagnostic, work_measurement_execution=dict(complete, Output_Matches=True)),
                    dict(diagnostic, work_measurement_execution={k: v for k, v in complete.items()
                                                                if k != "termination_source"})):
            with self.subTest(status=row["status"], source=row["verdict_source"]), self.assertRaises(ValueError):
                m.predict(row, self.model)

    def test_simulated_verdict_requires_explicit_output_evidence(self):
        work = forwarded(self.engine)
        normal = dict(work_measurement=work, exit_code=0, status="Accepted", verdict_source="stdout")
        receipt = dict(state="complete", authority="diagnostic_only", output_matches=False,
                       termination_source="file_output")
        diagnostic = dict(normal, status="Container Initialization Failed", verdict_source="durante_complete",
                          work_measurement_execution=receipt)
        accepted = dict(diagnostic, work_measurement_execution=dict(receipt, output_matches=True))
        limit = m.predict(work, self.model)["estimated_cpu_ms_ceil"]
        self.assertGreater(limit, 1)
        for row, outcome in ((normal, "Accepted"), (dict(normal, status="Wrong Answer"), "Wrong Answer"),
                             (diagnostic, "Wrong Answer"), (accepted, "Accepted")):
            plain = m._simulate(row, self.model, None)
            self.assertNotIn("simulated_verdict", plain)
            self.assertNotIn("simulated_verdict", plain["worker_projection"])
            worker_limit = plain["worker_projection"]["estimated_cpu_ms_ceil"]
            for ms in (limit, limit - 1, worker_limit, worker_limit - 1):
                simulated = m._simulate(row, self.model, ms)
                self.assertEqual(simulated.pop("simulated_verdict"),
                                 "Time Limit Exceeded" if ms < limit else outcome)
                self.assertEqual(simulated["worker_projection"].pop("simulated_verdict"),
                                 "Time Limit Exceeded" if ms < worker_limit else outcome)
                self.assertEqual(simulated, m.predict(work, self.model, limit_ms=ms))
        for row in (dict(normal, verdict_source="entry_state"), dict(normal, verdict_source="spj"),
                    dict(work_measurement=work, exit_code=0), work, direct()):
            priced = m._simulate(row, self.model, 1)
            self.assertNotIn("simulated_verdict", priced)
            self.assertNotIn("simulated_verdict", priced["worker_projection"])
        for row in (dict(normal, Limit_Ms=2), dict(normal, limit_ms=None), dict(normal, exit_code=1),
                    dict(diagnostic, work_measurement_execution=dict(receipt, output_matches=0))):
            with self.assertRaises(ValueError):
                m._simulate(row, self.model, 10)

    def test_worker_identity_and_declared_language(self):
        cpp = forwarded(self.engine)
        rust = dict(cpp, family="native")
        self.assertEqual(m.predict(dict(cpp, language="CPP20"), self.model),
                         m.predict(dict(work_measurement=rust, exit_code=0, lang="RUST2024"), self.model))
        for lang, raw in (("C17", cpp), ("FORTRAN2018", rust), ("PASCAL", rust)):
            with self.subTest(lang=lang):
                self.assertEqual(m.predict(dict(work_measurement=raw, exit_code=0, lang=lang), self.model),
                                 m.predict(cpp, self.model))
        for bad in (dict(direct(), installation=cpp["installation"]),
                    dict(cpp, lang="CPP20", language="C17"), dict(rust, lang="C17"),
                    dict(cpp, lang="PASCAL"), dict(cpp, lang="FORTRAN2018"),
                    dict(cpp, lang="GO"), dict(cpp, language=None), dict(cpp, lang="RUST2024"),
                    dict(work_measurement=rust, exit_code=0, lang="GO"),
                    dict(work_measurement=cpp, exit_code=0, lang="CPP20", language="RUST2024"),
                    dict(work_measurement=rust, exit_code=0, Lang="CPP20"),
                    dict(cpp, installation=dict(cpp["installation"], extra="field"))):
            with self.assertRaises(ValueError):
                m.predict(bad, self.model)

    def test_case_aliases_cannot_hide_conflicts_or_unsupported_modes(self):
        work = forwarded(self.engine)
        worker = dict(work_measurement=work, exit_code=0)
        for field in ("InstructionS", "ſignals_observed", "CPUID_PROFILE", "Activity", "LOCALITY",
                      "Latency_Bound", "Dispatch_Profile", "Meter_Protection", "Memory_operand_bytes",
                      "RUNTIME_DETERMINISM", "Disallowed_CPU_Features"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.predict(work | {field: None}, self.model)
        for row in (worker | {"Exit_code": 1}, worker | {"WORK_MEASUREMENT_EXECUTION": None},
                    worker | {"work_measurement_execution":
                              {"state": "complete", "authority": "diagnostic_only", "Clock": {}}},
                    work | {"installation": work["installation"] | {"Source_commit": "invalid"}}):
            with self.assertRaises(ValueError):
                m.predict(row, self.model)

    def test_single_round_even_on_big_products(self):
        prices = {"a": m.TICKS // 2, "b": m.TICKS // 2}
        model = {"prices": prices}
        self.assertEqual(m.estimate_ns({"a": 1, "b": 1}, model), 1)
        self.assertEqual(m.estimate_ns({"a": 2, "b": 1}, model), 2)
        self.assertEqual(m.estimate_ns({"a": 2**64 - 1, "b": 2**64 - 2}, model), 2**64 - 1)

    def test_optional_limit_only_compares_after_pricing(self):
        model = self.model | {"prices": {"launch": 2_000_000 * m.TICKS}}
        on_limit = m.predict(direct(), model, limit_ms=2)
        self.assertNotIn("worker_projection", on_limit)
        self.assertFalse(on_limit["simulated_over_limit"])
        self.assertTrue(on_limit["development_band_straddles_limit"])
        self.assertFalse(m.predict(direct(), model, limit_ms=100)["development_band_straddles_limit"])
        self.assertEqual(on_limit["estimated_cpu_ms_ceil"], 2)
        self.assertTrue(m.predict(direct(), model, limit_ms=1)["simulated_over_limit"])
        self.assertNotIn("simulated_over_limit", m.predict(direct(), model))
        model["prices"]["launch"] += 1
        after = m.predict(direct(), model, limit_ms=2)
        self.assertTrue(after["simulated_over_limit"])
        self.assertEqual(after["estimated_cpu_ns"], 2_000_001)
        self.assertEqual(after["reference_cpu_platform"], "GCE AMD Milan")
        self.assertEqual(after["estimated_cpu_ms_ceil"], 3)
        self.assertEqual(m.predict(direct(), model, limit_ms=100)["estimated_cpu_ns"], 2_000_001)
        for bad in (False, 0, -1, 2.0, 2**64):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                m.predict(direct(), model, limit_ms=bad)


class Envelopes(unittest.TestCase):
    @staticmethod
    def cli_tree():
        # One exec in the root, one child with its own nonzero exit.
        image = direct()
        image["activity"].update(activity_v2(periodic_changes=1, load_delay_x4=7,
                                            overlapped_divides=2, bounded_hops=7), changes=3)
        image["rep_locality"] = dict(version=1, movs_wide_bytes=0, movs_stream_bytes=0,
                                     stos_wide_bytes=7, stos_stream_bytes=7)

        def counts(n):
            row = {k: n * image[k] for k in ("instructions", "rep_entries", "rep_bytes",
                                             "unsupported_rep_entries", "signals_observed")}
            for name in ("rep_breakdown", "locality", "activity", "rep_locality"):
                row[name] = {key: val if key == "version" else n * val for key, val in image[name].items()}
            return row

        processes = [dict(counts(2), pid=17, images=2, exit_code=0, parent_pid=0, parent_segment=""),
                     dict(counts(1), pid=18, images=1, exit_code=7, parent_pid=17, parent_segment="17-1")]
        segments = [dict(counts(1), pid=17, segment="17-1", threads=1, exit_code=None),
                    dict(counts(1), pid=17, segment="17-2", threads=1, exit_code=0),
                    dict(counts(1), pid=18, segment="18-1", threads=2, exit_code=7)]
        report = dict(image | counts(3), root_pid=17, processes=processes, segments=segments,
                      process_count=2, image_count=3)
        return dict(schema=1, authority="diagnostic_only", integrity_verified=False, measurement=report,
                    measurement_contract=m.measurement_contract(),
                    execution=dict(state="complete", root_pid=17, cleanup_complete=True, exit_code=0))

    def test_cli_and_collector_verify_the_same_counters_before_pricing(self):
        model = m.read_model()
        run = self.cli_tree()
        report = run["measurement"]
        for version in (2, 1):
            if version == 1:
                for row in (report, *report["processes"], *report["segments"]):
                    row["activity"]["version"] = 1
                    del row["activity"]["periodic_changes"], row["activity"]["write_evictions"]
                    del row["activity"]["load_delay_x4"], row["activity"]["overlapped_divides"], row["activity"]["bounded_hops"], row["rep_locality"]
            summary = {k: v for k, v in report.items() if k not in ("processes", "segments", "root_pid")}
            expected = m.predict(summary, model)
            self.assertEqual(m.predict(run, model), expected)
            self.assertEqual(m.predict(report, model), expected)
            # Compensating edits leave the tree sum unchanged but the PIDs disagree.
            fields = ("periodic_changes", "load_delay_x4", "overlapped_divides", "bounded_hops") if version == 2 else ("changes",)
            for field in fields:
                bad = copy.deepcopy(run)
                segments = bad["measurement"]["segments"]
                segments[0]["activity"][field] -= 1
                segments[2]["activity"][field] += 1
                for payload in (bad, bad["measurement"]):
                    with self.subTest(version=version, field=field), self.assertRaises(ValueError):
                        m.predict(payload, model)

    def test_cli_rejects_inconsistent_tree_details(self):
        for name, edit in {
            "tree periodic": lambda r: r["activity"].update(periodic_changes=4),
            "process pair": lambda r: r["processes"][0]["locality"].update(serial_far=97),
            "REP locality": lambda r: r["segments"][0]["rep_locality"].update(movs_stream_bytes=1),
            "REP operation": lambda r: r["segments"][0]["rep_breakdown"].update(movs_entries=2, stos_entries=1),
            "interrupted": lambda r: r["segments"][1].update(signals_observed=1),
            "overflow": lambda r: r["processes"][0].update(instructions=2**64),
            "boolean zero": lambda r: r["segments"][2].update(unsupported_rep_entries=False),
            "missing spans": lambda r: r["segments"][0].pop("rep_locality"),
            "missing periodic": lambda r: r["segments"][0]["activity"].pop("periodic_changes"),
            "missing write": lambda r: r["segments"][0]["activity"].pop("write_evictions"),
            "tree write": lambda r: r["activity"].update(write_evictions=1),
            "unknown process": lambda r: r["segments"][0].update(pid=19),
            "wrong image count": lambda r: r["processes"][0].update(images=1),
            "wrong final exit": lambda r: r["segments"][1].update(exit_code=7),
            "duplicate image": lambda r: r["segments"][1].update(segment="17-1"),
            "wrong total": lambda r: r.update(image_count=4),
            "missing segments": lambda r: r.pop("segments"),
        }.items():
            run = self.cli_tree()
            edit(run["measurement"])
            with self.subTest(name=name), self.assertRaises(ValueError):
                m.unwrap(run)

    def test_cli_rejects_image_errors_even_when_all_sums_match(self):
        run = self.cli_tree()
        report = run["measurement"]
        first, second = report["segments"][:2]
        for row in (report, *report["processes"], *report["segments"]):
            row["activity"]["periodic_changes"] = 0
        self.assertEqual(m.unwrap(run), report)
        first["activity"]["version"] = 1
        del first["activity"]["periodic_changes"], first["activity"]["write_evictions"]
        del first["activity"]["load_delay_x4"], first["activity"]["overlapped_divides"], first["activity"]["bounded_hops"]
        with self.assertRaises(ValueError):
            m.unwrap(run)
        first["activity"].update(version=2, write_evictions=0, overlapped_divides=0, bounded_hops=0, load_delay_x4=0, periodic_changes=0)
        second["instructions"] += first["instructions"] - 1
        first["instructions"] = 1
        with self.assertRaises(ValueError):
            m.unwrap(run)

    def test_collector_root_failure_is_not_priced_when_the_wrapper_is_removed(self):
        run = self.cli_tree()
        report = run["measurement"]
        model = m.read_model()
        self.assertEqual(m.predict(report, model), m.predict(run, model))
        # The child already exited 7. Only the root status changes.
        run["execution"]["exit_code"] = 1
        report["processes"][0]["exit_code"] = 1
        report["segments"][1]["exit_code"] = 1
        compact = dict(direct(), root_pid=17, processes=[dict(pid=17, exit_code=1)])
        for row in (run, report, compact):
            with self.subTest(fields=sorted(row)), self.assertRaises(ValueError):
                m.predict(row, model)

    def test_cli_root_identity_and_exit_must_agree(self):
        root = dict(pid=17, exit_code=0)
        child = dict(pid=18, exit_code=7)
        report = dict(direct(), root_pid=17, processes=[child, root], process_count=2, image_count=2)
        outcome = dict(state="complete", root_pid=17, cleanup_complete=True, exit_code=0)
        run = dict(schema=1, authority="diagnostic_only", integrity_verified=False, measurement=report,
                   measurement_contract=m.measurement_contract(), execution=outcome)
        self.assertEqual(m.unwrap(run), report)
        for altered in (dict(run, execution=dict(outcome, root_pid=31)),
                        dict(run, execution=dict(outcome, root_pid=17.0)),
                        dict(run, measurement=dict(report, root_pid=18)),
                        dict(run, measurement=dict(report, processes=[child])),
                        dict(run, measurement=dict(report, processes=[root, root])),
                        dict(run, measurement=dict(report, processes=[child, dict(root, exit_code=1)])),
                        dict(run, measurement=dict(report, processes=[child, dict(root, exit_code=False)]))):
            with self.assertRaises(ValueError):
                m.unwrap(altered)

    def test_compact_diagnostic_requires_matching_raw_cpu_even_without_limits(self):
        model = m.read_model()
        outcome = dict(state="complete", authority="diagnostic_only", termination_source="stdout",
                       output_matches=True)
        run = dict(work_measurement=forwarded(model["engine"]), work_measurement_execution=outcome,
                   cpu_time_ns=1_000_000, cpu_time_ms=1, exit_code=0)
        expected = m._simulate(run, model, 10)
        self.assertEqual(expected["simulated_verdict"], "Accepted")
        for raw in (dict(raw_cpu_time_ns=1_000_000), dict(raw_cpu_time_ms=1),
                    dict(raw_cpu_time_ns=1_000_000, raw_cpu_time_ms=1)):
            self.assertEqual(m._simulate(run | raw, model, 10), expected)
        for raw in (dict(raw_cpu_time_ns=1_000_001), dict(raw_cpu_time_ms=2),
                    dict(raw_cpu_time_ns=False), dict(raw_cpu_time_ms=True)):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                m._simulate(run | raw, model, 10)

    def test_raw_limits_are_separate_from_nominal_limits_and_pricing(self):
        report = forwarded(m.read_model()["engine"])
        limits = dict(cpu_time_ms=1000, wall_time_ms=2000, memory_mb=256)
        complete = dict(state="complete", authority="diagnostic_only", output_matches=False,
                        termination_source="stdout", raw_limits=limits, nominal_limits=dict(time_ms=1, memory_mb=128))
        diagnostic = dict(status="Container Initialization Failed", verdict_source="durante_complete",
                          work_measurement=report, work_measurement_execution=complete, exit_code=0)
        run = dict(diagnostic, cpu_time_ns=10**9, cpu_time_ms=1000, wall_time_ms=2000, memory_kb=256*1024)
        price = m.read_model()
        # Some archives retain the execution receipt but omit raw telemetry.
        for valid in (diagnostic, run, dict(run, raw_cpu_time_ns=10**9, raw_cpu_time_ms=1000),
                      dict(run, cpu_time_ns=999_000_001), dict(run, cpu_time_ns=999_000_000, cpu_time_ms=999)):
            self.assertEqual(m.predict(valid, price), m.predict(report, price))
        for field, value in (("cpu_time_ns", 10**9 + 1), ("cpu_time_ns", 999_000_000), ("cpu_time_ms", 999),
                             ("cpu_time_ms", 1001), ("wall_time_ms", 2001),
                             ("memory_kb", 256*1024 + 1), ("memory_kb", -1), ("raw_cpu_time_ns", 10**9 - 1),
                             ("raw_cpu_time_ms", 999), ("cpu_time_ns", False), ("score", 0.0),
                             ("cpu_time_normalization", {}), ("Wall_time_ms", 2001)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.unwrap(run | {field: value})
        for invalid in (None, dict(limits, memory_mb=False), dict(limits, cpu_time_ms=0),
                        dict(limits, wall_time_ms=999), dict(limits, other=0)):
            with self.assertRaises(ValueError):
                m.unwrap(dict(run, work_measurement_execution=dict(complete, raw_limits=invalid)))
        nominal = dict(time_ms=1000, wall_time_ms=2000, memory_mb=256, output_bytes=64 << 20, workspace_bytes=1 << 30)
        receipt = dict(complete, nominal_limits=nominal)
        self.assertEqual(m.predict(dict(run, work_measurement_execution=receipt), price), m.predict(report, price))
        for field, value in (("time_ms", 1001), ("memory_mb", 257), ("wall_time_ms", 2001), ("time_ms", False),
                             ("memory_mb", 0), ("output_bytes", (64 << 20) + 1), ("workspace_bytes", -1),
                             ("Time_ms", 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = dict(receipt, nominal_limits=nominal | {field: value})
                m.predict(dict(run, work_measurement_execution=changed), price)
        for field in ("time_ms", "process_cpu_time_ms"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.predict(run | {field: -1}, price)
        for invalid in (None, {}, dict(time_ms=1), dict(memory_mb=128)):
            with self.assertRaises(ValueError):
                m.predict(dict(run, work_measurement_execution=dict(complete, nominal_limits=invalid)), price)

    def test_terminal_budget_agrees_with_durante_counters(self):
        report = direct()
        budget = dict(version=1, unit="instructions_plus_movs_stos_bytes_v1", limit=852021,
                      status="within_budget", observation="terminal", instructions=851979,
                      movs_bytes=10, stos_bytes=32, overflow_mask=0)
        run = dict(schema=1, authority="diagnostic_only", integrity_verified=False, measurement=report,
                   measurement_contract=m.measurement_contract(), work_budget=budget,
                   execution=dict(state="complete", cleanup_complete=True, exit_code=0))
        self.assertEqual(m.unwrap(run), report)
        for field, bad in (("status", "exceeded"), ("observation", "live"), ("limit", 852020),
                           ("instructions", 851978), ("overflow_mask", False), ("locality", {})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                m.unwrap(run | {"work_budget": budget | {field: bad}})

    def test_optional_worker_clock_can_only_attest_to_exact_work(self):
        report = forwarded(dict(client="c", drrun="d", core="lib"))
        progress = dict(instructions=851979, movs_bytes=10, stos_bytes=32)
        clock = dict(version=1, metric="instructions_plus_movs_stos_bytes_v1", budget=852021,
                     state="observed", progress=progress)
        done = dict(state="complete", authority="diagnostic_only", clock=clock)
        worker = dict(work_measurement=report, exit_code=0, work_measurement_execution=done)
        self.assertEqual(m.unwrap(worker), report)
        for diff in (dict(budget=852020), dict(version=True), dict(metric="time"),
                     dict(progress=progress | {"instructions": 851979.}),
                     dict(progress=None), dict(progress=list(progress)),
                     dict(progress=progress | {"movs_bytes": 11}), dict(state="unavailable"),
                     dict(progress=progress | {"activity": report["activity"]})):
            with self.subTest(change=diff), self.assertRaises(ValueError):
                m.unwrap(worker | {"work_measurement_execution": done | {"clock": clock | diff}})


class Limits(unittest.TestCase):
    def test_error_factor_is_symmetric_outward_and_nearest_rank(self):
        rows = [{"gce_samples_ns": [10]}] * 20
        self.assertEqual(m.development_factor(rows, [10] * 18 + [5, 100]), 2000)
        self.assertEqual(m.development_factor(rows, [10] * 18 + [20, 100]), 2000)
        self.assertEqual(m.development_factor([{"gce_samples_ns": [10, 11]}], [9]), 1167)
        model = {"training": {"p95_error_factor_x1000": 1167}}
        self.assertEqual(m.development_band(9, model), (7, 11))
        with self.assertRaises(ValueError):
            m.development_factor(rows, 20 * [0])

    def test_integer_margins_only_change_the_evaluation_limits(self):
        cases = [{"gce_samples_ns": [10_000_000] * 7}] * 3
        values = [8_000_000, 9_000_000, 12_000_000]
        self.assertEqual(m.integer_limits(cases, values),
                         dict(stable_inputs=3, false_pass=2, false_timeout=1, both_correct=0))
        self.assertEqual(m.integer_limits(cases, values, margin_pct=20),
                         dict(stable_inputs=3, false_pass=1, false_timeout=0, both_correct=2))
        self.assertEqual(m.integer_limits(cases, values, margin_pct=30)["both_correct"], 3)
        for value in (False, True, 0, 100, 1.0):
            with self.assertRaises(ValueError):
                m.integer_limits(cases, values, margin_pct=value)

    def test_even_sample_median_just_above_a_whole_millisecond_limit(self):
        # 110% of 5,454,545.5 ns is 6,000,000.05 ns, so the loose limit is 7 ms.
        row = {"gce_samples_ns": [5_454_546, 5_454_545] * 3}
        self.assertEqual(m.integer_limits([row], [6_000_001]),
                         dict(stable_inputs=1, false_pass=0, false_timeout=0, both_correct=1))

    def test_integer_ms_limits_and_strict_equality(self):
        def row(ns, low=None, high=None):
            return {"gce_samples_ns": [low or ns, *([ns] * 5), high or ns]}

        rows = [row(10_000_000)] * 4 + [row(1_000_000), row(10_000_000, low=9_000_000),
                                        row(10_000_000, high=11_000_001), row(10_000_001)]
        estimates = [9_000_000, 9_000_001, 11_000_000, 11_000_001, 100, 100, 100, 12_000_000]
        self.assertEqual(m.integer_limits(rows, estimates),
                         dict(stable_inputs=5, false_pass=1, false_timeout=1, both_correct=3))


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine, cls.train = m.training()
        cls.model = m.read_model()

    def test_per_problem_thresholds_and_unequal_input_counts(self):
        # Three of five inputs pass. The two solvers have 100% and 0%
        # within tolerance, so the equal-problem average must be 50%.
        rows = [dict(r, problem=group, gce_samples_ns=[100_000_000] * 7)
                for r, group in zip(self.train, "aaabb")]
        estimates = [70_000_000, 100_000_000, 130_000_000, 49_999_999, 200_000_001]
        scores = m.evaluate(rows, {"check": estimates})["scores"]["check"]
        self.assertEqual(scores["all"]["within_30pct"], 3)
        self.assertEqual(scores["problem_summary"], dict(
            n=2, mean_within_30pct=50, all_within_30pct=1,
            under_by_factor_two=1, over_by_factor_two=1,
            median_predicted_over_target={"a": 1.0, "b": 1.25}))
        exact = m.evaluate(rows[3:], {"check": [50_000_000, 200_000_000]})["scores"]["check"]
        self.assertEqual(exact["problem_summary"]["under_by_factor_two"], 0)
        self.assertEqual(exact["problem_summary"]["over_by_factor_two"], 0)

    def test_calibration_only_reads_training_work_and_reference(self):
        self.assertEqual(len(self.train), 984)
        self.assertEqual(self.model["training"]["problems"], 74)
        self.assertEqual(self.model, m.calibrate(self.engine, self.train))
        changed = copy.deepcopy(self.train)
        for row in changed:
            row.update(cpu_ns=1, wall_ns=1, language="other", first="v14")
            row["v14"]["instructions"] += 1
        self.assertEqual(self.model, m.calibrate(self.engine, changed))
        self.assertTrue(all(v >= 0 for v in self.model["prices"].values()))
        self.assertTrue(all(self.model["prices"][k] > 0 for k in m.native.BASE))

    def test_address_randomization_requires_separate_capture(self):
        with self.assertRaisesRegex(ValueError, "capture"):
            m.capture(m.HERE / "aslr128.jsonl", "fresh")
        engine, rows = m.capture(m.HERE / "aslr128.jsonl", "fresh", randomized=True)
        self.assertEqual(self.engine, engine)
        self.assertEqual(len(rows), 128)
        with self.assertRaisesRegex(ValueError, "capture"):
            m.capture(m.HERE / "fresh128.jsonl", "fresh", randomized=True)

    def test_no_solver_or_input_leakage(self):
        _, seen = m.capture(m.HERE / "native216.jsonl", "native")
        for group, path, n in (("fresh", "fresh128.jsonl", 128), ("atlas", "atlas512.jsonl", 512),
                               ("refine", "refine128.jsonl", 128)):
            engine, rows = m.capture(m.HERE / path, group)
            self.assertEqual(self.engine, engine)
            self.assertEqual(len(rows), n)
            m.distinct(seen, rows)
            for key in m.IDENTIFIERS:
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                    m.distinct(seen, [rows[0] | {key: seen[0][key]}])
            seen.extend(rows)

    def test_parallel_support_comes_from_calibration_walks(self):
        report = m.walks(self.model)
        trained = {name for name, item in report["walks"].items() if item["calibration"]}
        self.assertEqual(len(trained), 4)
        self.assertEqual(set(report["walks"]) - trained, {"walk1_holdout", "walk4_holdout"})
        self.assertEqual(report["archived_96ms"]["n"], 90)
        self.assertEqual(set(self.model["training"]["walk_only"]),
                         {"parallel_pairs", "parallel_far_regions_256", "parallel_far_regions_4096"})
        self.assertTrue(all(m.features(r)["parallel_pairs"] == 0 for r in self.train))
        for span in (256, 4096):
            prices = self.model["prices"]
            self.assertGreater(prices[f"parallel_far_regions_{span}"], 0)
            self.assertGreater(prices[f"serial_far_regions_{span}"], prices[f"parallel_far_regions_{span}"])

    def test_repricing_changes_only_distant_hops(self):
        frozen = json.loads((m.HERE / "basis.json").read_bytes())
        self.assertEqual(m.fingerprint(frozen), m.BASIS_SHA256)
        self.assertEqual(self.model["ridge"], frozen["ridge"])
        self.assertEqual({k: v for k, v in self.model["prices"].items() if k not in m.AREA},
                         {k: v for k, v in frozen["prices"].items() if k not in m.BASIS_FAR})
        self.assertEqual(self.model["training"]["walks"], 8)
        rows = m.area_walks()
        self.assertEqual(sorted(r["problem"] for r in rows),
                         ["load_l1_parallel", "load_l1_serial", "load_large_parallel", "load_large_serial"])
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 4)
        for r in rows:
            self.assertTrue(all(x > 0 for x in r["gce_samples_ns"]))


if __name__ == "__main__":
    unittest.main()
