import json
from pathlib import Path

from tests._support import WorkshopCase, make_pages

FIXTURE = json.loads((Path(__file__).resolve().parent.parent / 'examples' / 'backmarks.json')
                     .read_text(encoding='utf-8'))


def stock_sheets(name):
    return [json.loads(json.dumps(sheet)) for sheet in FIXTURE[name]['sheets']]


def stock_readings(name):
    return json.loads(json.dumps(FIXTURE[name]['readings']))


def probe(half_id='B-R', values=None):
    return {'probe_id': 'P', 'half_id': half_id, 'values': values or {'alpha': 'a', 'beta': 'b'}}


class BackmarkTests(WorkshopCase):
    def register_batch(self, press, batch='AMB', stock='single', readings=None, probes=None,
                       pages=None, scrap=False):
        plate = self.ok(press, '/proof/freeze', self.layout(press, pages=pages))
        sheets = stock_sheets(stock)
        readings = stock_readings(stock) if readings is None else readings
        if scrap:
            sheets.append(json.loads(json.dumps(FIXTURE['scrap'])))
            for reading in readings:
                reading['marks']['X-R'] = FIXTURE['scrap']['halves'][0]['marks']
        self.register(press, batch, plate['plate_id'], sheets)
        body = {'batch_id': batch, 'readings': readings,
                'probes': [probe()] if probes is None else probes}
        self.ok(press, '/press/backmarks', body)
        return plate, body

    def open_ambiguous(self, desk, package, job_id='book'):
        intake = self.ok(desk, '/binding/intakes', {'batch_id': package['batch_id'], 'package': package})
        self.ok(desk, '/binding/jobs', {'job_id': job_id, 'intake_id': intake['intake_id']})
        return intake

    def measure(self, desk, value='b', half_id='B-R', probe_id='P', job_id='book'):
        return self.ok(desk, '/binding/measurements',
                       {'job_id': job_id, 'half_id': half_id, 'probe_id': probe_id, 'value': value})

    def test_registration_validation(self):
        with self.press() as press:
            plate = self.ok(press, '/proof/freeze', self.layout(press))
            self.register(press, 'AMB', plate['plate_id'], stock_sheets('single'))
            one = stock_readings('single')[:1]
            self.rejected(press, '/press/backmarks',
                          {'batch_id': 'AMB', 'readings': one, 'probes': []}, 422, 'invalid_backmarks')
            short = stock_readings('single')
            del short[0]['marks']['B-R']
            self.rejected(press, '/press/backmarks',
                          {'batch_id': 'AMB', 'readings': short, 'probes': []}, 422, 'invalid_backmarks')
            bad_values = [probe(values={'alpha': 'a'})]
            self.rejected(press, '/press/backmarks',
                          {'batch_id': 'AMB', 'readings': stock_readings('single'), 'probes': bad_values},
                          422, 'invalid_backmarks')
            self.rejected(press, '/press/backmarks',
                          {'batch_id': 'NOPE', 'readings': stock_readings('single'), 'probes': []},
                          404, 'unknown_batch')
            good = self.ok(press, '/press/backmarks',
                           {'batch_id': 'AMB', 'readings': stock_readings('single'), 'probes': [probe()]})
            self.assertEqual(good['batch_id'], 'AMB')
            self.assertEqual([row['reading_id'] for row in good['readings']], ['alpha', 'beta'])

    def test_seal_rejects_blocked_batch_and_leaves_it_open(self):
        with self.press() as press:
            readings = stock_readings('single')
            readings[1]['marks'].update(FIXTURE['variants']['blocked']['beta_override'])
            self.register_batch(press, 'BLK', readings=readings)
            self.rejected(press, '/press/packages', {'batch_id': 'BLK'}, 409, 'incomplete_assembly')
            self.rejected(press, '/press/packages?id=BLK', None, 404, 'unissued_package')
            self.assertFalse(self.ok(press, '/press/batches?id=BLK')['sealed'])
            self.ok(press, '/press/backmarks',
                    {'batch_id': 'BLK', 'readings': stock_readings('single'), 'probes': [probe()]})
            repaired = self.ok(press, '/press/packages', {'batch_id': 'BLK'})
            self.assertEqual(repaired['version'], 2)

    def test_seal_uses_net_stock_and_drops_scrapped_probe(self):
        with self.press() as press:
            self.register_batch(press, 'AMB', scrap=True)
            self.ok(press, '/press/rejections', {'batch_id': 'AMB', 'sheet_id': 'X', 'reason': 'wet'})
            package = self.ok(press, '/press/packages', {'batch_id': 'AMB'})
            self.assertEqual(package['version'], 2)
            self.assertEqual({row['half_id'] for row in package['materials']}, {'A-L', 'A-R', 'B-L', 'B-R'})
            self.assertEqual([row['reading_id'] for row in package['readings']], ['alpha', 'beta'])
            self.assertEqual([row['probe_id'] for row in package['probes']], ['P'])
            self.assertEqual(self.ok(press, '/press/packages?id=AMB'), package)
            self.rejected(press, '/press/backmarks', {'batch_id': 'AMB', 'readings': stock_readings('single'),
                                                      'probes': []}, 409, 'sealed_batch')

    def test_tampered_ambiguous_package_is_refused(self):
        with self.press() as press:
            self.register_batch(press, 'AMB')
            package = self.ok(press, '/press/packages', {'batch_id': 'AMB'})
        with self.desk() as desk:
            broken = json.loads(json.dumps(package))
            broken['readings'] = broken['readings'][:1]
            self.rejected(desk, '/binding/intakes', {'batch_id': 'AMB', 'package': broken}, 422, 'bad_package')
            broken = json.loads(json.dumps(package))
            broken['probes'][0]['half_id'] = 'Z-Z'
            self.rejected(desk, '/binding/intakes', {'batch_id': 'AMB', 'package': broken}, 422, 'bad_package')
            broken = json.loads(json.dumps(package))
            broken['readings'].append(json.loads(json.dumps(broken['readings'][0])))
            broken['readings'][2]['reading_id'] = 'gamma'
            self.rejected(desk, '/binding/intakes', {'batch_id': 'AMB', 'package': broken}, 422, 'bad_package')
            self.ok(desk, '/binding/intakes', {'batch_id': 'AMB', 'package': package})

    def test_measurement_rules_and_placement_safety(self):
        with self.press() as press:
            self.register_batch(press, 'AMB', probes=[probe(half_id='A-L')])
            package = self.ok(press, '/press/packages', {'batch_id': 'AMB'})
        with self.desk() as desk:
            self.open_ambiguous(desk, package)
            before = self.ok(desk, '/binding/jobs?id=book')
            self.assertEqual(before['measurements'], [])
            self.assertEqual(before['remaining_readings'], ['alpha', 'beta'])
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'A-R', 'probe_id': 'P', 'value': 'b'},
                          422, 'unknown_probe')
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'A-L', 'probe_id': 'NONE', 'value': 'b'},
                          422, 'unknown_probe')
            self.rejected(desk, '/binding/placements',
                          {'job_id': 'book', 'half_id': 'A-L', 'direction': 'upright'},
                          409, 'incompatible_assembly')
            self.assertEqual(self.ok(desk, '/binding/jobs?id=book'), before)
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'A-L', 'probe_id': 'P', 'value': 'unknown'},
                          409, 'contradictory_value')
            self.assertEqual(self.ok(desk, '/binding/jobs?id=book'), before)
            measured = self.measure(desk, value='b', half_id='A-L')
            self.assertEqual(measured['remaining_readings'], ['beta'])
            self.assertEqual(measured['measurements'],
                             [{'half_id': 'A-L', 'probe_id': 'P', 'value': 'b'}])
            self.assertEqual(self.measure(desk, value='b', half_id='A-L'), measured)
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'A-L', 'probe_id': 'P', 'value': 'a'},
                          409, 'contradictory_value')
            self.rejected(desk, '/binding/placements',
                          {'job_id': 'book', 'half_id': 'B-R', 'direction': 'upright'},
                          409, 'incompatible_assembly')
            self.place(desk, 'A-L')
            self.place(desk, 'B-R', 'turned')
            receipt = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
            self.assertEqual(receipt['measurements'],
                             [{'half_id': 'A-L', 'probe_id': 'P', 'value': 'b'}])
            self.assertEqual([(row['half_id'], row['direction']) for row in receipt['halves']],
                             [('A-L', 'upright'), ('B-R', 'turned')])
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'A-L', 'probe_id': 'P', 'value': 'b'},
                          409, 'sealed_job')
            self.rejected(desk, '/binding/placements',
                          {'job_id': 'book', 'half_id': 'A-R', 'direction': 'upright'},
                          409, 'sealed_job')
        with self.desk() as desk:
            self.assertEqual(self.ok(desk, f"/handoff/receipts?id={receipt['receipt_id']}"), receipt)
            self.assertEqual(self.ok(desk, '/handoff/receipts', {'job_id': 'book'}), receipt)

    def test_determinate_batch_takes_no_measurements(self):
        package = self.issue()
        with self.desk() as desk:
            self.start_job(desk, package)
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'A-L', 'probe_id': 'P', 'value': 'a'},
                          409, 'not_ambiguous')

    def test_deferred_measurement_after_two_placements(self):
        with self.press() as press:
            pages = make_pages(2)
            self.register_batch(press, 'AMB', stock='double', probes=[probe(half_id='C-L')], pages=pages)
            package = self.ok(press, '/press/packages', {'batch_id': 'AMB'})
        with self.desk() as desk:
            self.open_ambiguous(desk, package)
            self.rejected(desk, '/binding/placements',
                          {'job_id': 'book', 'half_id': 'A-L', 'direction': 'upright'},
                          409, 'incompatible_assembly')
            self.rejected(desk, '/binding/measurements',
                          {'job_id': 'book', 'half_id': 'C-L', 'probe_id': 'P', 'value': 'b'},
                          409, 'unreadable_probe')
            self.place(desk, 'B-L')
            self.place(desk, 'A-R')
            measured = self.measure(desk, value='b', half_id='C-L')
            self.assertEqual(measured['remaining_readings'], ['beta'])
            self.place(desk, 'C-L')
            self.place(desk, 'D-R')
            receipt = self.ok(desk, '/handoff/receipts', {'job_id': 'book'})
            self.assertEqual([row['half_id'] for row in receipt['halves']], ['B-L', 'A-R', 'C-L', 'D-R'])
            self.assertEqual([row['origin'] for row in receipt['halves']],
                             ['tray/B-L', 'tray/A-R', 'tray/C-L', 'tray/D-R'])
