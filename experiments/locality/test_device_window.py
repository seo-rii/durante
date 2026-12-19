"""Matched sliding median inputs, checked without compiling either solver."""
from hashlib import sha256
from statistics import median_low
from unittest import TestCase

from . import device_window as study


class DeviceWindow(TestCase):
    def test_small_controls_use_lower_median_and_emit_every_window(self):
        cases = list(study.controls())
        self.assertEqual([(n, v) for _, n, v, _ in cases], [(n, v) for n in range(1, 9) for v in (0, 1)])
        for case in cases:
            with self.subTest(case=case):
                width = case[1]
                raw = study.make(*case)
                header, body = raw.splitlines()
                self.assertEqual(header, f"median 8 {width:05d}".encode())
                values = list(map(int, body.split()))
                self.assertEqual(len(values), 8)
                result = 14695981039346656037
                for end in range(width, 9):
                    value = median_low(values[end - width:end])
                    result = ((result ^ value) * 1099511628211) % 2**64
                self.assertEqual(study.oracle(raw), result)

    def test_full_samples_preserve_value_set_and_input_length_across_orders_and_widths(self):
        expected = {
            0xA54FF53A: "7e1d8e2aa1d290635d181f3b2d43545f9f7b40989bd11d5abbb957b870a3d84f",
            0x510E527F: "b7c2910b411abc4ac3c197e541b00c4fdce52d2a1698834faa73524f6e930b7f",
        }
        self.assertEqual(study.SIZES, {"window": (63, 511, 4095, 32767)})
        for seed, digest in expected.items():
            sample = study.make("window", 63, 0, seed).split(b"\n", 1)[1]
            self.assertEqual(sha256(sample).hexdigest(), digest)
            values = sample.split()
            self.assertEqual((len(values), len(set(values))), (192_000, 192_000))
            self.assertTrue(all(len(v) == 8 and v.isdigit() and v[0] != ord("0") for v in values))
            ordered = b" ".join(sorted(values)) + b"\n"
            self.assertNotEqual(sample, ordered)
            for width in study.SIZES["window"]:
                for variant, body in enumerate((sample, ordered)):
                    raw = study.make("window", width, variant, seed)
                    self.assertEqual(len(raw), 1_728_020)
                    self.assertEqual(raw, f"median 192000 {width:05d}\n".encode() + body)

    def test_reject_unregistered_width_and_invalid_controls(self):
        for args in (("median", 1, 0, 1), ("window", 0, 1, 1), ("window", 9, 0, 1),
                     ("window", 63, 2, 1), ("window", 63, True, 1), ("window", 63, 1, 0),
                     ("window", 63, 1, 2**32), ("window", True, 0, 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                study.make(*args)
