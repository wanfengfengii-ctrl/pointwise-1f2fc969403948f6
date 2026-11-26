from tests._support import WorkshopCase, evidence, make_pages, witness_sheets


class ProofTests(WorkshopCase):
    def test_freezes_read_order(self):
        with self.press() as press:
            draft = self.layout(press)
            plate = self.ok(press, '/proof/freeze', draft)
            saved = self.ok(press, f"/proof/plates?id={plate['plate_id']}")
        expected = [['p1', 'upright'], ['p2', 'upright'], ['p3', 'upright'], ['p4', 'upright']]
        self.assertEqual(plate['proof']['read_order'], expected)
        self.assertEqual(saved, plate)
        self.assertEqual([half['slot'] for half in saved['proof']['halves']], ['1-left', '1-right'])

    def test_revision_validation(self):
        pages = make_pages()
        duplicate = [dict(row) for row in pages]
        duplicate[1]['page_id'] = duplicate[0]['page_id']
        wrong_direction = [dict(row) for row in pages]
        wrong_direction[1]['direction'] = 'sideways'
        tied = [dict(row) for row in pages]
        tied[1]['order'] = tied[0]['order']
        with self.press() as press:
            for bad in (duplicate, wrong_direction, tied, []):
                self.rejected(press, '/edition/revisions', {'title': 'Invalid draft', 'pages': bad},
                              422, 'invalid_revision')
            first = self.layout(press, pages=pages)
            self.assertEqual(first['revision_id'], 1)
            plate = self.ok(press, '/proof/freeze', first)
            newer = self.layout(press, pages=[{**row, 'page_id': f"new-{row['page_id']}"} for row in pages])
            self.assertEqual(newer['revision_id'], 2)
            old = self.ok(press, f"/proof/plates?id={plate['plate_id']}")
            self.assertEqual(old['proof']['read_order'], [['p1', 'upright'], ['p2', 'upright'],
                                                          ['p3', 'upright'], ['p4', 'upright']])

    def test_reverse_cut_coordinates(self):
        with self.press() as press:
            draft = self.layout(press)
            faces = draft['sheets'][0]['faces']
            observed = {face['observed']: face['page_id'] for face in faces if face['face'] == 'back'}
            self.assertEqual(observed, {'left': 'p4', 'right': 'p2'})
            first = self.ok(press, '/proof/freeze', draft)
            second = self.ok(press, '/proof/freeze', draft)
            self.assertEqual(first['proof'], second['proof'])
            self.register(press, 'SAT', first['plate_id'], witness_sheets()[:1])
            issued = self.ok(press, '/press/packages', {'batch_id': 'SAT'})
        folded = [half['pages'] for half in first['proof']['halves']]
        expected = [[['p1', 'upright'], ['p2', 'upright']], [['p3', 'upright'], ['p4', 'upright']]]
        self.assertEqual(folded, expected)
        stock_slots = {row['half_id']: row['slot'] for row in issued['materials']}
        expected_slots = {'A-L': '1-left', 'A-R': '1-right'}
        self.assertEqual(stock_slots, expected_slots)
        evidence('例1.reverse_cut_coordinates', {'paper': draft['paper'], 'faces': faces},
                 expected, folded, expected_slots, stock_slots,
                 ['proof/directions.py', 'proof/cutting.py', 'proof/check.py', 'press/halves.py'],
                 '长边翻背观察右对应实体左。按实体左正背再右正背手排 p1、p2、p3、p4。')

    def test_rejects_wrong_fold(self):
        with self.press() as press:
            draft = self.layout(press)
            plate = self.ok(press, '/proof/freeze', draft)
            wrong = self.ok(press, '/proof/layout', {'revision_id': draft['revision_id'], 'paper': 'long-edge',
                                                     'front_direction': 'upright', 'back_direction': 'upright'})
            error = self.rejected(press, '/proof/freeze', wrong, 422, 'proof_conflict')
            self.assertEqual([conflict['position'] for conflict in error['details']], [2, 4])
            self.assertEqual({item['code'] for item in error['details']}, {'reading_direction'})
            self.rejected(press, f"/proof/plates?id={plate['plate_id'] + 1}", None, 404, 'unknown_plate')
            self.assertEqual(self.ok(press, f"/proof/plates?id={plate['plate_id']}"), plate)
            self.register(press, 'OLD', plate['plate_id'], witness_sheets()[:1])
            self.assertEqual(self.ok(press, '/press/packages', {'batch_id': 'OLD'})['plate_id'], plate['plate_id'])

    def test_short_edge_and_missing_or_swapped_grid_positions(self):
        with self.press() as press:
            draft = self.layout(press, paper='short-edge', back='upright')
            good = self.ok(press, '/proof/freeze', draft)
            self.assertEqual(good['proof']['halves'][0]['pages'], [['p1', 'upright'], ['p2', 'upright']])
            faces = draft['sheets'][0]['faces']
            missing = {**draft, 'sheets': [{'folio': 1, 'faces': faces[:-1]}]}
            self.rejected(press, '/proof/freeze', missing, 422, 'bad_layout')
            swapped = [dict(face) for face in faces]
            swapped[2]['page_id'], swapped[3]['page_id'] = swapped[3]['page_id'], swapped[2]['page_id']
            conflict = self.rejected(press, '/proof/freeze', {**draft, 'sheets': [{'folio': 1, 'faces': swapped}]},
                                     422, 'proof_conflict')
            self.assertEqual([(row['position'], row['code']) for row in conflict['details']],
                             [(2, 'page_order'), (4, 'page_order')])
