import argparse
import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Problem(Exception):
    def __init__(self, code, message, status=422, details=None):
        super().__init__(message)
        self.status = status
        self.payload = {'error': code, 'message': message}
        if details is not None:
            self.payload['details'] = details


def object_value(value, code):
    if not isinstance(value, dict):
        raise Problem(code, 'Expected a JSON object')
    return value


def text(value, field, code):
    if not isinstance(value, str) or not value or value != value.strip():
        raise Problem(code, f'{field} must be nonempty text without surrounding whitespace')
    value.encode('utf-8', errors='strict')
    return value


def positive_integer(value, field, code):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise Problem(code, f'{field} must be a positive 64-bit integer')
    return value


def query_id(args, *, numeric=False):
    if set(args) != {'id'} or len(args['id']) != 1:
        raise Problem('bad_request', 'Supply exactly one id query argument', 400)
    value = args['id'][0]
    if not numeric:
        return text(value, 'id', 'bad_request')
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise Problem('bad_request', 'id must be a positive integer', 400)
    return positive_integer(int(value), 'id', 'bad_request')


def json_text(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


@contextmanager
def database(path, *, write=False):
    connection = sqlite3.connect(path, isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def _reject_constant(value):
    raise ValueError(f'Invalid JSON number {value}')


def _read_json(handler):
    if handler.headers.get_content_type() != 'application/json':
        raise Problem('bad_request', 'Send an application/json body', 400)
    length = handler.headers.get('Content-Length', '')
    if not length.isascii() or not length.isdecimal() or len(length) > 19:
        raise Problem('bad_request', 'A valid Content-Length is required', 400)
    try:
        raw = handler.rfile.read(int(length))
        value = json.loads(raw.decode('utf-8'), parse_constant=_reject_constant)
    except (ValueError, OverflowError, RecursionError) as error:
        raise Problem('bad_request', 'Malformed JSON body', 400) from error
    if not isinstance(value, dict):
        raise Problem('bad_request', 'The request body must be an object', 400)
    return value


def json_server(path, port, routes):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, value):
            data = json_text(value).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _dispatch(self, method):
            try:
                target = urlsplit(self.path)
                route = routes.get((method, target.path))
                if route is None:
                    raise Problem('unknown_route', 'No such endpoint', 404)
                if method == 'POST':
                    if target.query:
                        raise Problem('bad_request', 'Send POST fields in the JSON body', 400)
                    args = _read_json(self)
                else:
                    args = parse_qs(target.query, keep_blank_values=True, strict_parsing=True)
                with database(path, write=method == 'POST') as db:
                    result = route(db, args)
            except Problem as error:
                self._send(error.status, error.payload)
            except (ValueError, UnicodeError):
                self._send(400, {'error': 'bad_request', 'message': 'Invalid request encoding'})
            except sqlite3.Error:
                self._send(500, {'error': 'storage_error', 'message': 'The database operation failed'})
            else:
                self._send(200, result)

        def do_GET(self):
            self._dispatch('GET')

        def do_POST(self):
            self._dispatch('POST')

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def run_service(factory, description, default_port):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('database')
    parser.add_argument('--port', type=int, default=default_port)
    args = parser.parse_args()
    with factory(args.database, args.port) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
