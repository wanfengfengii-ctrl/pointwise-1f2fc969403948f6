import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bind.routes import serve_binding_desk
from demo import request, running
from press.routes import serve_press_workbench


def make_pages(folios=1):
    return [{'page_id': f'p{number}', 'order': number * 10, 'direction': 'upright'}
            for number in reversed(range(1, folios * 4 + 1))]


def cut(half_id, side, marks, directions=('upright',)):
    return {'half_id': half_id, 'cut': side, 'origin': f'tray/{half_id}',
            'marks': list(marks), 'directions': list(directions)}


def sheet(sheet_id, halves, folio=1, imprint='blue-cover'):
    return {'sheet_id': sheet_id, 'folio': folio, 'imprint': imprint, 'halves': halves}


def witness_sheets(*, crossed=False):
    directions = ('upright', 'turned')
    a = ('A-join', 'A-turn')
    b = ('B-join', 'B-turn')
    right_a, right_b = (b, a) if crossed else (a, b)
    return [sheet('A', [cut('A-L', 'left', a[::-1], directions), cut('A-R', 'right', right_a, directions)]),
            sheet('B', [cut('B-L', 'left', b[::-1], directions), cut('B-R', 'right', right_b, directions)])]


def evidence(case_id, input_, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id,
        'input': input_,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': code_paths,
        'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True), flush=True)


class WorkshopCase(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory(prefix='folding-test-')))
        self.press_db = directory / 'press.sqlite'
        self.desk_db = directory / 'desk.sqlite'

    def press(self, path=None):
        return running(serve_press_workbench, self.press_db if path is None else path)

    def desk(self, path=None):
        return running(serve_binding_desk, self.desk_db if path is None else path)

    def ok(self, port, route, body=None):
        status, value = request(port, route, body)
        self.assertEqual(status, 200, value)
        return value

    def rejected(self, port, route, body, status, code):
        actual_status, value = request(port, route, body)
        self.assertEqual((actual_status, value.get('error')), (status, code), value)
        return value

    def layout(self, press, *, pages=None, paper='long-edge', back='turned'):
        revision = self.ok(press, '/edition/revisions',
                           {'title': 'Workshop booklet', 'pages': make_pages() if pages is None else pages})
        return self.ok(press, '/proof/layout', {'revision_id': revision['revision_id'], 'paper': paper,
                                                'front_direction': 'upright', 'back_direction': back})

    def register(self, press, batch_id, plate_id, sheets):
        for printed in sheets:
            self.ok(press, '/press/sheets', {'batch_id': batch_id, 'plate_id': plate_id, **printed})

    def issue(self, *, crossed=False, path=None):
        with self.press(path) as press:
            plate = self.ok(press, '/proof/freeze', self.layout(press))
            self.register(press, 'SAT', plate['plate_id'], witness_sheets(crossed=crossed))
            return self.ok(press, '/press/packages', {'batch_id': 'SAT'})

    def start_job(self, desk, package, job_id='book'):
        intake = self.ok(desk, '/binding/intakes', {'batch_id': package['batch_id'], 'package': package})
        self.ok(desk, '/binding/jobs', {'job_id': job_id, 'intake_id': intake['intake_id']})
        return intake

    def place(self, desk, half_id, direction='upright', job_id='book'):
        return self.ok(desk, '/binding/placements', {'job_id': job_id, 'half_id': half_id, 'direction': direction})
