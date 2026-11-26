import sqlite3

from tests._support import WorkshopCase, evidence


class BindingTests(WorkshopCase):
    def _run_mix(self, package, desk_file, crossed):
        with self.desk(desk_file) as desk:
            self.start_job(desk, package)
            self.place(desk, 'A-L')
            first = self.ok(desk, '/binding/jobs?id=book')
            second = {'job_id': 'book', 'half_id': 'B-R', 'direction': 'upright'}
            if crossed:
                self.ok(desk, '/binding/placements', second)
                retained = self.ok(desk, '/binding/jobs?id=book')['placements']
                self.assertEqual([row['half_id'] for row in retained], ['A-L', 'B-R'])
            else:
                self.rejected(desk, '/binding/placements', second, 409, 'incompatible_assembly')
                retained = self.ok(desk, '/binding/jobs?id=book')['placements']
                self.assertEqual(retained, first['placements'])
                self.rejected(desk, '/handoff/receipts', {'job_id': 'book'}, 409, 'incomplete_assembly')
                self.rejected(desk, '/handoff/receipts?id=1', None, 404, 'unknown_receipt')
                self.place(desk, 'A-R')
            signed = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
            return retained, self.ok(desk, f"/handoff/receipts?id={signed['receipt_id']}")

    def test_rejects_incompatible_half(self):
        package = self.issue()
        crossed_package = self.issue(crossed=True, path=self.press_db.with_name('cross-press.sqlite'))
        self.assertEqual(package['materials'], crossed_package['materials'])
        same, first = self._run_mix(package, self.desk_db, False)
        crossed, second = self._run_mix(crossed_package, self.desk_db.with_name('cross-desk.sqlite'), True)
        actual = [[[row['half_id'], row['direction']] for row in actions] for actions in (same, crossed)]
        expected = [[['A-L', 'upright']], [['A-L', 'upright'], ['B-R', 'upright']]]
        self.assertEqual(actual, expected)
        passed = [[[row['half_id'], row['sheet_id'], row['direction'], row['origin'], row['batch_id'], row['plate_id']]
                   for row in receipt['halves']] for receipt in (first, second)]
        signed_expected = [[['A-L', 'A', 'upright', 'tray/A-L', 'SAT', 1],
                            ['A-R', 'A', 'upright', 'tray/A-R', 'SAT', 1]],
                           [['A-L', 'A', 'upright', 'tray/A-L', 'SAT', 1],
                            ['B-R', 'B', 'upright', 'tray/B-R', 'SAT', 1]]]
        self.assertEqual(passed, signed_expected)
        evidence('例6', {'first': ['A-L', 'upright'], 'second': ['B-R', 'upright'],
                        'cases': ['same', 'crossed']}, expected, actual, signed_expected, passed,
                 ['press/dispatch.py', 'bind/eligibility.py', 'bind/placement.py', 'handoff/provenance.py'],
                 '同纸甲左只接甲右，交叉甲左只接乙右。完工逐件对照实际扫描和原托盘条目。')

    def test_duplicate_scan(self):
        package = self.issue()
        with self.desk() as desk:
            intake = self.start_job(desk, package)
            first = self.place(desk, 'A-L')
            self.rejected(desk, '/binding/placements', {'job_id': 'book', 'half_id': 'A-L', 'direction': 'upright'},
                          409, 'duplicate_half')
            self.rejected(desk, '/binding/jobs', {'job_id': 'another', 'intake_id': intake['intake_id']},
                          409, 'intake_in_use')
            state = self.ok(desk, '/binding/jobs?id=book')
            self.assertEqual(state['placements'], [first['placement']])
            self.assertEqual(self.place(desk, 'A-R')['job']['status'], 'ready')

    def test_orientation(self):
        package = self.issue()
        with self.desk() as desk:
            self.start_job(desk, package)
            first = self.place(desk, 'A-L', 'turned')
            for direction, code in (('sideways', 'wrong_direction'), ('upright', 'incompatible_assembly')):
                self.rejected(desk, '/binding/placements', {'job_id': 'book', 'half_id': 'A-R', 'direction': direction},
                              409, code)
                self.assertEqual(self.ok(desk, '/binding/jobs?id=book')['placements'], [first['placement']])
            self.place(desk, 'A-R', 'turned')
            receipt = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
        self.assertEqual([(row['half_id'], row['direction']) for row in receipt['halves']],
                         [('A-L', 'turned'), ('A-R', 'turned')])

    def test_rejects_partial_close(self):
        package = self.issue()
        with self.desk() as desk:
            self.start_job(desk, package)
            first = self.place(desk, 'A-L')
            self.rejected(desk, '/handoff/receipts', {'job_id': 'book'}, 409, 'incomplete_assembly')
            self.rejected(desk, '/handoff/receipts?id=1', None, 404, 'unknown_receipt')
            state = self.ok(desk, '/binding/jobs?id=book')
            self.assertEqual(state['status'], 'partial')
            self.assertEqual(state['placements'], [first['placement']])
            self.place(desk, 'A-R')
            self.assertEqual(len(self.ok(desk, '/handoff/receipts', {'job_id': 'book'})['halves']), 2)

    def test_receipt_survives_reopen(self):
        package = self.issue()
        with self.desk() as desk:
            self.start_job(desk, package)
            self.place(desk, 'B-R', 'turned')
            self.place(desk, 'B-L', 'turned')
            first = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
        with self.desk() as desk:
            recovered = self.ok(desk, f"/handoff/receipts?id={first['receipt_id']}")
            self.assertEqual(recovered, first)
            self.assertEqual(self.ok(desk, '/handoff/receipts', {'job_id': 'book'}), first)
            self.assertEqual(self.ok(desk, '/binding/jobs?id=book')['status'], 'sealed')
            self.rejected(desk, f"/handoff/receipts?id={first['receipt_id'] + 1}", None, 404, 'unknown_receipt')
        self.assertEqual([(row['half_id'], row['direction'], row['sheet_id'], row['origin'])
                          for row in recovered['halves']],
                         [('B-R', 'turned', 'B', 'tray/B-R'), ('B-L', 'turned', 'B', 'tray/B-L')])

    def test_reinitialize_preserves_operator_changes(self):
        with self.press() as press:
            draft = self.layout(press)
            plate = self.ok(press, '/proof/freeze', draft)
            from tests._support import witness_sheets
            self.register(press, 'SAT', plate['plate_id'], witness_sheets())
            inspection = self.ok(press, '/press/rejections', {'batch_id': 'SAT', 'sheet_id': 'A', 'reason': 'Torn'})
            package = self.ok(press, '/press/packages', {'batch_id': 'SAT'})
        with self.press() as press:
            revision = self.ok(press, f"/edition/revisions?id={draft['revision_id']}")
            self.assertEqual(revision['title'], 'Workshop booklet')
            self.assertEqual(self.ok(press, '/press/batches?id=SAT')['rejections'], inspection['rejections'])
            self.assertEqual(self.ok(press, '/press/packages?id=SAT'), package)
        with self.desk() as desk:
            intake = self.start_job(desk, package)
            first = self.place(desk, 'B-L')
        with self.desk() as desk:
            self.assertEqual(self.ok(desk, f"/binding/intakes?id={intake['intake_id']}"), intake)
            self.assertEqual(self.ok(desk, '/binding/jobs?id=book')['placements'], [first['placement']])
            self.place(desk, 'B-R')
            receipt = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
        with self.desk() as desk:
            self.assertEqual(self.ok(desk, f"/handoff/receipts?id={receipt['receipt_id']}"), receipt)

    def test_failed_receipt_rolls_back_job_seal(self):
        package = self.issue()
        with self.desk() as desk:
            self.start_job(desk, package)
            self.place(desk, 'A-L')
            self.place(desk, 'A-R')
            before = self.ok(desk, '/binding/jobs?id=book')
            with sqlite3.connect(self.desk_db) as db:
                db.execute("CREATE TRIGGER stop_issue BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'blocked'); END")
            self.rejected(desk, '/handoff/receipts', {'job_id': 'book'}, 500, 'storage_error')
            self.assertEqual(self.ok(desk, '/binding/jobs?id=book'), before)
            self.rejected(desk, '/handoff/receipts?id=1', None, 404, 'unknown_receipt')
            with sqlite3.connect(self.desk_db) as db:
                db.execute('DROP TRIGGER stop_issue')
            self.assertEqual(self.ok(desk, '/handoff/receipts', {'job_id': 'book'})['receipt_id'], 1)
