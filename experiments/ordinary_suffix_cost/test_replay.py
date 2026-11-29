import copy
import json
from pathlib import Path
import unittest

from guest import assess, schedule
from replay import verify_trace

class Verify(unittest.TestCase):
    def test_counterbalanced_schedule(self):
        plan=json.loads((Path(__file__).resolve().parent/'plan.json').read_bytes())
        primary=list(schedule(plan,'primary'))
        repeat=list(schedule(plan,'repeat'))
        self.assertEqual(len(set(primary)),192)
        self.assertEqual(len(primary),192)
        for first,second in zip(primary,repeat,strict=True):
            self.assertEqual(first[:-1],second[:-1])
            self.assertNotEqual(first[-1],second[-1])

    def test_budget_must_stop_live(self):
        report={'execution':{'cleanup_complete':True,'records_cleanup_complete':True,'state':'work_budget_exceeded',
                             'work_budget_killed_processes':1},
                'work_budget':{'overflow_mask':0,'limit':10,'unit':'instructions_plus_movs_stos_bytes_v1','instructions':11,
                               'movs_bytes':0,'stos_bytes':0,'status':'exceeded','observation':'live'}}
        self.assertEqual(assess(report,123,'','',True,10),[11,0,0])
        for section,field,value in [('work_budget','observation','terminal'),('work_budget','instructions',10),
                                    ('execution','state','wall_timeout')]:
            bad=copy.deepcopy(report)
            bad[section][field]=value
            with self.assertRaises(AssertionError):
                assess(bad,123,'','',True,10)

    def test_catch_wrong_cpu(self):
        row={'report':{'execution':{'root_pid':42}}}
        with self.assertRaises(AssertionError):
            verify_trace('run [000] sched_process_exec: filename=/var/tmp/durante-pr/dynamorio/bin64/drrun pid=42 old_pid=42', [row])
