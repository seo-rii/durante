"""Synthetic checks for archived division transfers, without running the programs."""
from io import BytesIO
import tarfile
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import division
from experiments.locality.archive_panel import digest


class Division(TestCase):
    def test_counts_inputs_and_executables_separately_at_exact_error_boundaries(self):
        known = dict(cohort="known_elf", binary_sha256="a", gce_samples_ns=[100, 101] * 4)
        new = dict(cohort="new_elf", binary_sha256="b", gce_samples_ns=[100] * 6)
        rows = [known, new, known, new, dict(new, binary_sha256="c")]
        result = division.comparisons(rows, [120, 80, 121, 130, 131])
        # 121 is outside 20% of 100.5 ns even though rounding the median up would admit it.
        self.assertEqual(result["known_elf"], dict(n=2, executables=1, within_20pct=1, within_30pct=2))
        self.assertEqual(result["new_elf"], dict(n=3, executables=2, within_20pct=1, within_30pct=2))
        with self.assertRaises(ValueError):
            division.comparisons(rows, [120])

    def test_repeated_elf_and_input_rejected_before_collection(self):
        spec = dict(workload_id="gcd_seed_a", binary_sha256="elf", input_sha256="input")
        with patch.object(division.mixed_transfer, "prior_rows", return_value=[spec]), \
                patch.object(division.child_samples, "acquisition", return_value=(dict(cases=[spec]), {})), \
                self.assertRaisesRegex(ValueError, "repeated division input"):
            division.references()

    def test_archived_elf_and_exact_stdin_including_empty_input(self):
        raw = BytesIO()
        with tarfile.open(fileobj=raw, mode="w:xz") as bundle:
            member = tarfile.TarInfo("bin/test/Main")
            member.size = 3
            bundle.addfile(member, BytesIO(b"elf"))
        spec = dict(binary_archive="experiments/data.tar.xz", archive_member=member.name,
                    binary_sha256=digest(b"elf"), archive_sha256=digest(raw.getvalue()))
        rows = [dict(spec, input_sha256=digest(value), stdin_hex=value.hex()) for value in (b"", b"1\n")]
        with patch.object(division.child_samples, "registered", return_value=raw.getvalue()) as read, \
                patch.object(division, "REFERENCE", division.model.fingerprint(rows)):
            self.assertEqual(list(division.inputs(rows, None)), [(rows[0], b"elf", b""), (rows[1], b"elf", b"1\n")])
            read.assert_called_once_with("data.tar.xz", spec["archive_sha256"])
            with self.assertRaises(ValueError):
                list(division.inputs(rows[::-1], None))
            for change in (dict(binary_sha256=digest(b"other")), dict(stdin_hex="01")):
                altered = [rows[0] | change]
                with self.subTest(change=change), \
                        patch.object(division, "REFERENCE", division.model.fingerprint(altered)), \
                        self.assertRaisesRegex(ValueError, "digest mismatch"):
                    list(division.inputs(altered, None))
