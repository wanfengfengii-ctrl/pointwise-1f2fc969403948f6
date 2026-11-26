import json
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from bind.routes import serve_binding_desk
from press.routes import serve_press_workbench


@contextmanager
def running(factory, path):
    server = factory(path, 0)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def request(port, route, payload=None):
    connection = HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        if payload is None:
            connection.request('GET', route)
        else:
            connection.request('POST', route, json.dumps(payload).encode('utf-8'),
                               {'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def _success(port, path, body=None):
    status, value = request(port, path, body)
    if status != 200:
        raise RuntimeError(f'{path} returned {status}: {value}')
    return value


def run_day(sample, directory):
    press_path = directory / 'press.sqlite'
    desk_path = directory / 'desk.sqlite'
    batch = sample['batch_id']
    job = sample['job_id']
    with running(serve_press_workbench, press_path) as press:
        revision = _success(press, '/edition/revisions', {'title': sample['title'], 'pages': sample['pages']})
        layout = _success(press, '/proof/layout', {'revision_id': revision['revision_id'], **sample['layout']})
        plate = _success(press, '/proof/freeze', layout)
        for sheet in sample['sheets']:
            _success(press, '/press/sheets', {'batch_id': batch, 'plate_id': plate['plate_id'], **sheet})
        inspection = _success(press, '/press/rejections', {'batch_id': batch, **sample['reject']})
        package = _success(press, '/press/packages', {'batch_id': batch})
    with running(serve_binding_desk, desk_path) as desk:
        intake = _success(desk, '/binding/intakes', {'batch_id': batch, 'package': package})
        _success(desk, '/binding/jobs', {'job_id': job, 'intake_id': intake['intake_id']})
        placements = [_success(desk, '/binding/placements', {'job_id': job, **item})
                      for item in sample['placements']]
        receipt = _success(desk, '/handoff/receipts', {'job_id': job})
    with running(serve_binding_desk, desk_path) as desk:
        recovered = _success(desk, f"/handoff/receipts?id={receipt['receipt_id']}")
    return {
        'plate': plate,
        'inspection': inspection,
        'package': package,
        'intake': intake,
        'placements': placements,
        'receipt': receipt,
        'recovered': recovered,
    }


def load_sample():
    path = Path(__file__).resolve().parent / 'examples' / 'day.json'
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    with TemporaryDirectory(prefix='folding-day-') as directory:
        result = run_day(load_sample(), Path(directory))
    print(json.dumps({
        'read_order': result['plate']['proof']['read_order'],
        'rejections': result['inspection']['rejections'],
        'issued_halves': [row['half_id'] for row in result['package']['materials']],
        'recovered_receipt': result['recovered'],
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
