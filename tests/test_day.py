from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from demo import load_sample, run_day
from tests._support import evidence


class WorkshopDayTests(TestCase):
    def test_complete_day_over_http(self):
        with TemporaryDirectory(prefix='folding-day-test-') as directory:
            result = run_day(load_sample(), Path(directory))
        issued = [row['half_id'] for row in result['package']['materials']]
        actual = {'read_order': [page for page, _ in result['plate']['proof']['read_order']], 'issued': issued,
                  'rejected': [row['sheet_id'] for row in result['inspection']['rejections']]}
        expected = {'read_order': ['p1', 'p2', 'p3', 'p4'], 'issued': ['SAT-A-L', 'SAT-A-R'], 'rejected': ['SAT-B']}
        self.assertEqual(actual, expected)
        self.assertEqual(result['intake']['snapshot'], result['package'])
        self.assertEqual([item['job']['status'] for item in result['placements']], ['partial', 'ready'])
        self.assertEqual(result['recovered'], result['receipt'])
        self.assertEqual(result['recovered']['batch_id'], 'SATURDAY-PROOF')
        recovered = [[row['half_id'], row['direction'], row['origin']] for row in result['recovered']['halves']]
        expected_halves = [['SAT-A-L', 'upright', '托盘甲左'], ['SAT-A-R', 'upright', '托盘甲右']]
        self.assertEqual(recovered, expected_halves)
        evidence('例8', {'sample': 'examples/day.json', 'removed_sheet': 'SAT-B'}, expected, actual,
                 expected_halves, recovered,
                 ['proof/check.py', 'press/dispatch.py', 'bind/placement.py', 'handoff/receipts.py'],
                 '四页按输入整数排序。剔除乙纸后只剩联号 J17 的甲左和甲右，回查应列原托盘和直放方向。')
