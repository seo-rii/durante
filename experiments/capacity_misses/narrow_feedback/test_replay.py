import unittest
from fractions import Fraction as F

import replay


class FeedbackPrices(unittest.TestCase):
    def test_distinct_feature_prices_match_the_training_pair(self):
        ref = dict(work=100, feedback=0, word=10, cpu_us=dict(native=[47,50,53]))
        alt = dict(work=102, feedback=4, word=25, cpu_us=dict(native=[85,100,110]))
        for key, expected in (("feedback", F(49,2)), ("word", F(98,5))):
            price = replay.fit(ref,alt,key)
            self.assertEqual(price,expected)
            self.assertEqual(replay.score(alt,key,price)/replay.score(ref,key,price),2)

    def test_missing_or_nonpositive_price(self):
        ref = dict(work=30, feedback=1, cpu_us=dict(native=[3]))
        for work,feature in ((10,2),(61,3),(60,5)):
            alt = dict(work=work, feedback=feature, cpu_us=dict(native=[6]))
            self.assertIsNone(replay.fit(ref,alt,"feedback"))

    def test_complete_native_pairing_and_inclusive_limit(self):
        self.assertEqual(replay.verdict([10,12],[14,15],F(3,2)),"AC")
        self.assertEqual(replay.verdict([10,12],[16,20],F(3,2)),"mixed")
        self.assertEqual(replay.verdict([10,12],[19,20],F(3,2)),"TLE")
