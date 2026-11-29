import json
import tarfile
import unittest
from pathlib import Path

from replay import reader
from study import GRAPHS, NEW, SOLVERS, counters, schedule

HERE = Path(__file__).resolve().parent


class ClockReceipts(unittest.TestCase):
    def test_forecast_precedes_every_new_native(self):
        cells = schedule()
        self.assertEqual(len(cells), len(set(cells)))
        self.assertEqual(len(cells), 264)
        self.assertEqual({s for _, s, _, _ in cells[:216]}, set(SOLVERS))
        self.assertTrue(all(s == NEW and m != 'native' for _, s, _, m in cells[216:252]))
        self.assertEqual({g for g, _, _, _ in cells[252:]}, set(GRAPHS))
        self.assertTrue(all(s == NEW and m == 'native' for _, s, _, m in cells[252:]))

    def test_both_mode_requires_live_and_terminal_agreement(self):
        registration = json.loads((HERE / 'registration.json').read_bytes())
        sha = next(v['sha256'] for v in registration['files'] if v['file'] == 'reader.py')
        receipts = json.loads((HERE / 'evidence/cloud.json').read_bytes())
        parser = reader(sha, receipts['registration']['commit'])
        with tarfile.open(HERE / 'evidence/guest.tar.gz') as raw:
            rows = [json.loads(line) for line in raw.extractfile('output/trials.jsonl')]
            row = next(r for r in rows if r['mode'] == 'both')
            pid = row['pid']
            prefix = 'output/t%03d/' % row['index']
            records = raw.extractfile(prefix + 'records/process-%d.jsonl' % pid).read()
            live = raw.extractfile(prefix + 'live.bin').read()
        report = parser.aggregate({pid: parser.parse_records(pid, records)}, pid)
        self.assertEqual(counters(report, 'both', live), row['features'])
        wrong_little_endian_word = bytearray(live)
        wrong_little_endian_word[16] ^= 1
        with self.assertRaises(AssertionError):
            counters(report, 'both', wrong_little_endian_word)
        with self.assertRaises(AssertionError):
            counters(report, 'latency', live)

    def test_price_bound_uses_conservative_extremes_and_free_intercept(self):
        from ordering import compare_pair
        accept = dict(cell=['g1', 's'], native_max=4, low=dict(a=6, b=0))
        timeout = dict(cell=['g2', 's'], native_min=12, high=dict(a=3, b=0))
        bound = compare_pair(accept, timeout, ('a', 'b'))
        self.assertEqual(bound['nonnegative_prediction_ratio_ceiling'], 1)
        self.assertEqual(bound['unavoidable_max_error_percent'], 50)
        timeout['high']['b'] = 1
        self.assertIsNone(compare_pair(accept, timeout, ('a', 'b')))
