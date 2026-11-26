from copy import deepcopy

from tests._support import WorkshopCase, cut, evidence, make_pages, sheet, witness_sheets


class DispatchTests(WorkshopCase):
    def test_receives_after_press_shutdown(self):
        package = self.issue()
        with self.desk() as desk:
            intake = self.ok(desk, '/binding/intakes', {'batch_id': 'SAT', 'package': package})
            self.assertEqual(self.ok(desk, f"/binding/intakes?id={intake['intake_id']}"), intake)
            self.assertEqual(self.ok(desk, '/binding/intakes', {'batch_id': 'SAT', 'package': package}), intake)
        self.assertEqual(intake['batch_id'], 'SAT')
        self.assertEqual(intake['snapshot'], package)

    def test_distinct_physical_sheets(self):
        package = self.issue()
        with self.desk() as desk:
            intake = self.ok(desk, '/binding/intakes', {'batch_id': 'SAT', 'package': package})
        stock = {row['half_id']: [row['sheet_id'], row['origin']] for row in intake['snapshot']['materials']}
        self.assertEqual(stock, {'A-L': ['A', 'tray/A-L'], 'A-R': ['A', 'tray/A-R'],
                                 'B-L': ['B', 'tray/B-L'], 'B-R': ['B', 'tray/B-R']})
        self.assertEqual({row['imprint'] for row in package['materials']}, {'blue-cover'})
        for field in ('layout', 'proof', 'marks'):
            self.assertNotIn(field, package)
            self.assertTrue(all(field not in item for item in package['materials']))

    def test_package_relations(self):
        same = self.issue()
        crossed = self.issue(crossed=True, path=self.press_db.with_name('cross-press.sqlite'))
        self.assertEqual(same['materials'], crossed['materials'])
        self.assertEqual(same['slots'], crossed['slots'])
        self.assertNotEqual(same['joins'], crossed['joins'])
        verdicts = []
        for label, package in (('same', same), ('crossed', crossed)):
            with self.desk(self.desk_db.with_name(f'{label}.sqlite')) as desk:
                intake = self.start_job(desk, package)
                stored = self.ok(desk, f"/binding/intakes?id={intake['intake_id']}")
                self.assertEqual(stored['snapshot']['joins'], package['joins'])
                verdicts.append([['A-L', 'upright'], ['B-R', 'upright']] in stored['snapshot']['joins'][0])
        self.assertEqual(verdicts, [False, True])
        evidence('例3.package_relations', {'half_pair': ['A-L', 'B-R'], 'direction': 'upright',
                                          'same_right_marks': ['A-join', 'B-join'],
                                          'crossed_right_marks': ['B-join', 'A-join']},
                 [False, True], verdicts, [False, True], verdicts,
                 ['press/dispatch.py', 'press/batches.py', 'bind/intake.py'],
                 '甲左直放接出 A-join。乙右直放仅在交叉批以 A-join 进入。')

    def test_rejects_mixed_batch(self):
        with self.press() as press:
            plate = self.ok(press, '/proof/freeze', self.layout(press))
            self.register(press, 'SAT', plate['plate_id'], witness_sheets()[:1])
            other = sheet('C', [cut('C-L', 'left', ('edge', 'C')), cut('C-R', 'right', ('C', 'edge'))])
            self.register(press, 'SUN', plate['plate_id'], [other])
            package = self.ok(press, '/press/packages', {'batch_id': 'SAT'})
            other_package = self.ok(press, '/press/packages', {'batch_id': 'SUN'})
        with self.desk() as desk:
            intake = self.ok(desk, '/binding/intakes', {'batch_id': 'SAT', 'package': package})
            mixed = deepcopy(package)
            mixed['materials'][0] = other_package['materials'][0]
            self.rejected(desk, '/binding/intakes', {'batch_id': 'SAT', 'package': mixed}, 422, 'bad_package')
            self.rejected(desk, f"/binding/intakes?id={intake['intake_id'] + 1}", None, 404, 'unknown_intake')
            self.assertEqual(self.ok(desk, f"/binding/intakes?id={intake['intake_id']}"), intake)

    def test_excludes_rejected_sheet(self):
        with self.press() as press:
            plate = self.ok(press, '/proof/freeze', self.layout(press))
            self.register(press, 'SAT', plate['plate_id'], witness_sheets())
            inspection = self.ok(press, '/press/rejections', {'batch_id': 'SAT', 'sheet_id': 'A', 'reason': 'Smudged'})
            self.assertEqual([item['sheet_id'] for item in inspection['sheets']], ['A', 'B'])
            self.assertEqual(inspection['rejections'], [{'sheet_id': 'A', 'reason': 'Smudged'}])
            first = self.ok(press, '/press/packages', {'batch_id': 'SAT'})
            self.assertEqual([row['half_id'] for row in first['materials']], ['B-L', 'B-R'])
            self.assertEqual(len(first['joins'][0]), 2)
            self.rejected(press, '/press/rejections', {'batch_id': 'SAT', 'sheet_id': 'B', 'reason': 'Later'},
                          409, 'sealed_batch')
            self.assertEqual(self.ok(press, '/press/packages?id=SAT'), first)
            self.assertEqual(self.ok(press, '/press/packages', {'batch_id': 'SAT'}), first)

    def test_no_complete_assembly(self):
        with self.press() as press:
            plate = self.ok(press, '/proof/freeze', self.layout(press))
            only = witness_sheets()[0]
            loose = sheet('C', [cut('C-L', 'left', ('edge', 'unmatched'))])
            self.register(press, 'SAT', plate['plate_id'], [only, loose])
            self.ok(press, '/press/rejections', {'batch_id': 'SAT', 'sheet_id': 'A', 'reason': 'Faulty ink'})
            self.rejected(press, '/press/packages', {'batch_id': 'SAT'}, 409, 'no_complete_assembly')
            self.rejected(press, '/press/packages?id=SAT', None, 404, 'unissued_package')
            self.assertFalse(self.ok(press, '/press/batches?id=SAT')['sealed'])
            self.register(press, 'SAT', plate['plate_id'], [sheet('D', [cut('D-R', 'right', ('unmatched', 'edge'))])])
            repaired = self.ok(press, '/press/packages', {'batch_id': 'SAT'})
            self.assertEqual(repaired['joins'], [[[['C-L', 'upright'], ['D-R', 'upright']]]])

    def test_rejects_duplicate_or_conflicting_registration_atomically(self):
        with self.press() as press:
            layout = self.layout(press)
            first = self.ok(press, '/proof/freeze', layout)
            other = self.ok(press, '/proof/freeze', layout)
            self.register(press, 'SAT', first['plate_id'], witness_sheets()[:1])
            before = self.ok(press, '/press/batches?id=SAT')
            b = witness_sheets()[1]
            body = {'batch_id': 'SAT', 'plate_id': other['plate_id'], **b}
            self.rejected(press, '/press/sheets', body, 409, 'plate_mismatch')
            body['plate_id'] = first['plate_id']
            b['halves'][1]['sheet_id'] = 'not-B'
            self.rejected(press, '/press/sheets', body, 422, 'invalid_sheet')
            del b['halves'][1]['sheet_id']
            b['halves'][1]['half_id'] = 'A-R'
            self.rejected(press, '/press/sheets', body, 409, 'duplicate_material')
            self.assertEqual(self.ok(press, '/press/batches?id=SAT'), before)
            b['halves'][1]['half_id'] = 'B-R'
            self.ok(press, '/press/sheets', body)

    def test_adjacent_joins_without_a_complete_path_cannot_seal(self):
        with self.press() as press:
            plate = self.ok(press, '/proof/freeze', self.layout(press, pages=make_pages(2)))
            self.register(press, 'SAT', plate['plate_id'], [
                sheet('A', [cut('A-L', 'left', ('edge', 'a')), cut('A-R', 'right', ('a', 'dead'))]),
                sheet('B', [cut('B-R', 'right', ('unfed', 'bridge'))]),
                sheet('C', [cut('C-L', 'left', ('bridge', 'c')), cut('C-R', 'right', ('c', 'edge'))], folio=2),
            ])
            self.rejected(press, '/press/packages', {'batch_id': 'SAT'}, 409, 'no_complete_assembly')
            self.register(press, 'SAT', plate['plate_id'], [sheet('D', [cut('D-R', 'right', ('a', 'bridge'))])])
            package = self.ok(press, '/press/packages', {'batch_id': 'SAT'})
        with self.desk() as desk:
            self.start_job(desk, package)
            self.rejected(desk, '/binding/placements', {'job_id': 'book', 'half_id': 'A-R', 'direction': 'upright'},
                          409, 'incompatible_assembly')
            for half_id in ('C-R', 'A-L', 'D-R', 'C-L'):
                self.place(desk, half_id)
            receipt = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
            self.assertEqual([item['half_id'] for item in receipt['halves']], ['C-R', 'A-L', 'D-R', 'C-L'])

    def test_rejects_package_that_needs_the_same_half_twice(self):
        package = self.issue()
        only = deepcopy(package['materials'][0])
        self.assertEqual(only['half_id'], 'A-L')
        reused = {**only, 'cut': 'right', 'slot': '1-right'}
        package['materials'] = [only, reused]
        package['joins'] = [[[['A-L', 'upright'], ['A-L', 'upright']]]]
        with self.desk() as desk:
            self.rejected(desk, '/binding/intakes', {'batch_id': 'SAT', 'package': package}, 422, 'bad_package')
            self.rejected(desk, '/binding/intakes?id=1', None, 404, 'unknown_intake')
