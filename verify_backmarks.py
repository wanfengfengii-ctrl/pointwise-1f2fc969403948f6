"""Replay published folding-workshop scenarios through the HTTP endpoints."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from bind.routes import serve_binding_desk
from check_project import main as check_project
from demo import load_sample, request, run_day, running
from press.routes import serve_press_workbench


FIXTURE = Path(__file__).resolve().parent / 'examples' / 'backmarks.json'


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def call(port, route, payload=None, *, status=200):
    actual, value = request(port, route, payload)
    require(actual == status, f'{route}: expected HTTP {status}, got {actual}: {value}')
    return value


def issue(path, case):
    fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
    variant = fixture['variants'][case]
    stock = fixture[variant['stock']]
    sheets = stock['sheets']
    readings = stock['readings']
    readings[1]['marks'].update(variant.get('beta_override', {}))
    values = {'alpha': 'a', 'beta': 'b'}
    probe = {'probe_id': 'P', 'half_id': variant['probe_half'], 'values': values}
    probes = [probe]
    if variant.get('scrap'):
        sheets.append(fixture['scrap'])
        for reading in readings:
            reading['marks']['X-R'] = fixture['scrap']['halves'][0]['marks']
        probes.append({'probe_id': 'discarded', 'half_id': 'X-R', 'values': values})
    sample = load_sample()
    pages = sample['pages']
    if variant['stock'] == 'double':
        pages.extend({'page_id': f'p{number}', 'order': 100 + number, 'direction': 'upright'}
                     for number in range(5, 9))
    batch = {'batch_id': case}
    with running(serve_press_workbench, path) as press:
        revision = call(press, '/edition/revisions', {'title': sample['title'], 'pages': pages})
        layout = call(press, '/proof/layout', {'revision_id': revision['revision_id'], **sample['layout']})
        plate = call(press, '/proof/freeze', layout)
        for sheet in sheets:
            call(press, '/press/sheets', {**batch, 'plate_id': plate['plate_id'], **sheet})
        call(press, '/press/backmarks', {**batch, 'readings': readings, 'probes': probes})
        if variant.get('scrap'):
            call(press, '/press/rejections', {**batch, 'sheet_id': 'X', 'reason': '墨迹未干'})
        if case == 'blocked':
            error = call(press, '/press/packages', batch, status=409)
            call(press, f'/press/packages?id={case}', status=404)
            state = call(press, f'/press/batches?id={case}')
            require(state['sealed'] is False, state)
            return {'case': case, 'rejected_issue': error}, probe
        package = call(press, '/press/packages', batch)
        require(package['version'] == 2, package)
        require('X-R' not in {row['half_id'] for row in package['materials']}, package)
        require(call(press, f'/press/packages?id={case}') == package, 'package changed after issue')
        return package, probe


def open_book(desk, package, job):
    intake = call(desk, '/binding/intakes', {'batch_id': package['batch_id'], 'package': package})
    require(intake['snapshot'] == package, intake)
    return call(desk, '/binding/jobs', {**job, 'intake_id': intake['intake_id']})


def place(desk, job, half, direction='upright'):
    return call(desk, '/binding/placements', {**job, 'half_id': half, 'direction': direction})


def unchanged_on_rejection(desk, view, route, payload, status=409):
    before = call(desk, view)
    error = call(desk, route, payload, status=status)
    require(call(desk, view) == before, f'{route} changed the job after rejection')
    return error


def feature(directory, case, reading='beta'):
    package, probe = issue(directory / 'press.sqlite', case)
    if case == 'blocked':
        return package
    desk_path = directory / 'desk.sqlite'
    job = {'job_id': 'book'}
    view = '/binding/jobs?id=book'
    measurement = {'half_id': probe['half_id'], 'probe_id': probe['probe_id'],
                   'value': probe['values'][reading]}
    measure_route = '/binding/measurements'
    observed = {}
    with running(serve_binding_desk, desk_path) as desk:
        opened = open_book(desk, package, job)
        require(opened['measurements'] == [] and opened['remaining_readings'] == ['alpha', 'beta'], opened)
        if case in ('covered', 'deferred'):
            observed['rejected_first_placement'] = unchanged_on_rejection(
                desk, view, '/binding/placements', {**job, 'half_id': 'A-L', 'direction': 'upright'})
        if case == 'covered':
            unchanged_on_rejection(desk, view, measure_route, {**job, **measurement, 'half_id': 'A-R'}, 422)
        else:
            observed['unreadable_before_placement'] = unchanged_on_rejection(
                desk, view, measure_route, {**job, **measurement})
            if case == 'opened':
                place(desk, job, 'A-L')
            else:
                place(desk, job, 'B-L')
                place(desk, job, 'A-R')
        unchanged_on_rejection(desk, view, measure_route, {**job, **measurement, 'value': 'unknown'})
        measured = call(desk, measure_route, {**job, **measurement})
        require(measured['remaining_readings'] == [reading] and measured['measurements'] == [measurement],
                measured)
        require(call(desk, measure_route, {**job, **measurement}) == measured, 'measurement was recorded twice')
    with running(serve_binding_desk, desk_path) as desk:
        require(call(desk, view) == measured, 'job lost measurements on restart')
        if case == 'deferred':
            right = 'C-R' if reading == 'alpha' else 'D-R'
            place(desk, job, 'C-L')
            place(desk, job, right)
            expected = [('B-L', 'upright'), ('A-R', 'upright'), ('C-L', 'upright'), (right, 'upright')]
        else:
            if case == 'covered':
                place(desk, job, 'A-L')
            right, direction = ('A-R', 'upright') if reading == 'alpha' else ('B-R', 'turned')
            other, other_direction = ('B-R', 'turned') if reading == 'alpha' else ('A-R', 'upright')
            unchanged_on_rejection(desk, view, '/binding/placements',
                                   {**job, 'half_id': other, 'direction': other_direction})
            place(desk, job, right, direction)
            expected = [('A-L', 'upright'), (right, direction)]
        receipt = call(desk, '/handoff/receipts', job)
        require(receipt['measurements'] == [measurement], receipt)
        actual_halves = [(item['half_id'], item['direction'], item['origin']) for item in receipt['halves']]
        require(actual_halves == [(half, direction, f'tray/{half}') for half, direction in expected], receipt)
    with running(serve_binding_desk, desk_path) as desk:
        recovered = call(desk, f"/handoff/receipts?id={receipt['receipt_id']}")
        require(recovered == receipt == call(desk, '/handoff/receipts', job), 'receipt changed on replay')
    return {'case': case, **observed, 'after_measurement': measured, 'recovered_receipt': recovered}


def demo_mode():
    """Show the covered case: refused first placement, measurement, then finish."""
    with TemporaryDirectory(prefix='backmarks-demo-') as directory:
        result = feature(Path(directory), 'covered', 'beta')
    first = result['rejected_first_placement']
    receipt = result['recovered_receipt']
    print(json.dumps({
        'refused_first_placement': {
            'half_id': 'A-L', 'direction': 'upright',
            'error': first['error'], 'message': first['message'],
        },
        'measurement': result['after_measurement']['measurements'],
        'remaining_readings_after_measurement': result['after_measurement']['remaining_readings'],
        'receipt': {
            'receipt_id': receipt['receipt_id'],
            'job_id': receipt['job_id'],
            'halves': [{'half_id': item['half_id'], 'direction': item['direction'],
                        'origin': item['origin']} for item in receipt['halves']],
            'measurements': receipt['measurements'],
        },
        'reopened_receipt_matches': True,
    }, ensure_ascii=False, indent=2))


def seed_v1(directory):
    directory.mkdir(parents=True, exist_ok=True)
    sample = load_sample()
    result = run_day(sample, directory)
    job = {'job_id': 'pending-v1'}
    with running(serve_binding_desk, directory / 'pending.sqlite') as desk:
        open_book(desk, result['package'], job)
        place(desk, job, 'SAT-A-L')
        pending = call(desk, '/binding/jobs?id=pending-v1')
    require(pending['status'] == 'partial', pending)
    expected = {'pending': pending, 'receipt': result['receipt']}
    (directory / 'legacy-expectations.json').write_text(json.dumps(expected), encoding='utf-8')


def read_v1(directory):
    expected = json.loads((directory / 'legacy-expectations.json').read_text(encoding='utf-8'))
    receipt = expected['receipt']
    with running(serve_binding_desk, directory / 'desk.sqlite') as desk:
        old = call(desk, f"/handoff/receipts?id={receipt['receipt_id']}")
        require(old == receipt, old)
    job = {'job_id': 'pending-v1'}
    with running(serve_binding_desk, directory / 'pending.sqlite') as desk:
        pending = call(desk, '/binding/jobs?id=pending-v1')
        require(pending == expected['pending'], pending)
        place(desk, job, 'SAT-A-R')
        finished = call(desk, '/handoff/receipts', job)
        require(set(finished) == set(receipt) and finished['halves'] == receipt['halves'], finished)
    print(json.dumps({'v1_recovered': old, 'v1_finished': finished}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('legacy', 'seed-v1', 'read-v1', 'verify', 'demo'))
    parser.add_argument('directory', nargs='?', type=Path)
    args = parser.parse_args()
    if args.mode in ('seed-v1', 'read-v1'):
        if args.directory is None:
            parser.error('this mode requires a fixture directory')
        action = seed_v1 if args.mode == 'seed-v1' else read_v1
        action(args.directory)
        return
    if args.directory is not None:
        parser.error('this mode uses temporary directories')
    if args.mode == 'legacy':
        with TemporaryDirectory(prefix='backmarks-v1-') as directory:
            seed_v1(Path(directory))
            read_v1(Path(directory))
        return
    if args.mode == 'demo':
        demo_mode()
        return
    cases = [('covered', 'beta')]
    if args.mode == 'verify':
        if check_project():
            raise SystemExit(1)
        cases.extend((('opened', 'alpha'), ('opened', 'beta'), ('blocked', 'beta'), ('deferred', 'beta')))
    for case, reading in cases:
        with TemporaryDirectory(prefix=f'backmarks-{case}-') as directory:
            result = feature(Path(directory), case, reading)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
