"""Verify physical channel layouts and independent per-pass distances."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, pitch
from collect import Invalid


def answer(values, reference, offsets):
    """Re-evaluate each calibration on the decoded signed differences."""
    differences = values.astype(np.int64) - reference
    errors = np.zeros(len(values), dtype=np.int64)
    for x in offsets:
        errors += np.square(differences - int(x)).sum(axis=1)
    total = sum(i * int(v) for i, v in enumerate(errors, 1))
    return f"{total}\n".encode()


class Pitch(TestCase):
    def test_small_oracle(self):
        values = np.array([[0, 5, 9], [7, 6, 5]], dtype=np.uint32)
        self.assertEqual(answer(values, [1, 4, 8], [0, 2]), b"194\n")

    def test_channels_and_answers(self):
        samples = pitch.STUDY.plan()["samples"]
        for n in pitch.SIZES:
            q = 12582912 // (768 * n)
            baseline, _ = pitch.generate(n, 1)
            dense = np.frombuffer(baseline, dtype="<u4")
            canonical = dense[4+n+q:].reshape(768, n)
            self.assertEqual(len(np.unique(canonical, axis=0)), 768)
            for step in pitch.PITCHES:
                data, expected = pitch.generate(n, step)
                self.assertEqual(samples[f"{n}/{step}"],
                                 dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=len(data)))
                self.assertLess(len(data), 4 << 20)
                words = np.frombuffer(data, dtype="<u4")
                self.assertEqual(list(words[:4]), [n, 768, step, q])
                reference, offsets, recording = np.split(words[4:], [n, n+q])
                self.assertEqual(list(offsets[:2]), [0, 31])
                self.assertLessEqual(int(offsets.max()), 31)
                self.assertLessEqual(int(reference.max()), 4095)
                self.assertLessEqual(int(recording.max()), 4095)
                np.testing.assert_array_equal(words[4:4+n+q], dense[4:4+n+q])
                frames = recording.reshape(768 // step, n, step)
                self.assertEqual(frames.strides[1], 4 * step)
                channels = frames.transpose(0, 2, 1).reshape(768, n)
                np.testing.assert_array_equal(channels, canonical)
                self.assertEqual(answer(channels, reference, offsets), expected)

    def test_invalid_samples(self):
        for params in [(0, 1), (128, 0), (1024, 5), (128, 1024)]:
            with self.assertRaises(Invalid):
                pitch.generate(*params)

    def test_comparisons(self):
        labels = set(pitch.labels())
        self.assertEqual(len(labels), 96)

        def check(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, p = a.split("/")
                y, m, q = b.split("/")
                self.assertEqual(n, m)
                if choices:
                    self.assertEqual(p, q)
                    self.assertTrue(x.endswith("-plain"))
                    self.assertEqual(y, x.replace("-plain", "-checked"))
                else:
                    self.assertEqual((x, p), (y, "1"))
                    self.assertGreater(int(q), 1)
            return set(rows)

        with patch.object(pitch.trial, "contrasts", check):
            groups = pitch.comparisons(None)
        self.assertEqual(len(groups["methods"]), 48)
        self.assertEqual(len(groups["strides"]), 88)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        for key in ("by_build", "by_size", "by_pitch"):
            self.assertEqual(set.union(*groups[key].values()), groups["strides"])
            self.assertEqual(sum(map(len, groups[key].values())), 88)

    def test_frozen_result(self):
        result = pitch.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2304))
        for side, arm in result["arms"].items():
            new = side == "plus"
            groups = [arm[k] for k in ("methods", "strides")]
            self.assertEqual(arm["absolute"]["within"]["130"], 66 if new else 39)
            self.assertEqual([g["stable"]["n"] for g in groups], [0, 24])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [0, 22] if new else [0, 8])
            self.assertEqual([g["error"]["within"]["130"] for g in groups], [33, 60] if new else [18, 60])
            slow = [g["thresholds"]["200"] for g in groups]
            self.assertEqual([g["slower"] for g in slow], [0, 0])
            self.assertEqual([g["durante"]["detected"] for g in slow], [0, 0])
            self.assertEqual([g["durante"]["closer"] for g in slow], [48, 76] if new else [46, 81])
            first = arm["methods"]["first"]
            agreed = first["agreed"]
            self.assertEqual(agreed["n"], 35)
            self.assertEqual(agreed["durante"]["both"], 26 if new else 27)
            self.assertEqual(agreed["cpu"]["both"], 25)
            self.assertEqual(first["durante"]["worse_of_two"]["within"]["130"], 32 if new else 16)
