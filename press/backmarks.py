"""Back-mark reading registration and storage.

A batch can carry several candidate readings of the same physical back marks.
The press registers those readings plus the probes that the binding desk may
measure on site.  Readings must cover every cut that was registered at the
time of registration; coverage of the net (usable) stock is re-checked when
the batch is sealed.
"""

import json

from press.batches import BatchStore
from workbench import Problem, json_text, object_value, text


MAX_READINGS = 4
MIN_READINGS = 2
MAX_PROBES = 4


def _registered_halves(batch):
    return {half.half_id for sheet in batch.sheets for half in sheet.halves}


def _pair(value, field):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem('invalid_backmarks', f'{field} needs an [entry, exit] pair of marks')
    return [text(mark, field, 'invalid_backmarks') for mark in value]


def parse_backmarks(batch, body):
    registered = _registered_halves(batch)
    readings_value = body.get('readings')
    if not isinstance(readings_value, list) or not MIN_READINGS <= len(readings_value) <= MAX_READINGS:
        raise Problem('invalid_backmarks', f'Supply {MIN_READINGS} to {MAX_READINGS} candidate readings')
    readings = []
    reading_ids = set()
    for item in readings_value:
        row = object_value(item, 'invalid_backmarks')
        if set(row) != {'reading_id', 'marks'}:
            raise Problem('invalid_backmarks', 'A reading needs exactly reading_id and marks')
        reading_id = text(row['reading_id'], 'reading_id', 'invalid_backmarks')
        if reading_id in reading_ids:
            raise Problem('invalid_backmarks', 'Repeated reading id')
        reading_ids.add(reading_id)
        marks = row['marks']
        if not isinstance(marks, dict):
            raise Problem('invalid_backmarks', 'marks must be an object keyed by half id')
        if set(marks) != registered:
            raise Problem('invalid_backmarks', 'Each reading must cover every registered cut exactly once')
        parsed = {half_id: _pair(marks[half_id], 'mark') for half_id in registered}
        readings.append({'reading_id': reading_id, 'marks': parsed})
    probes_value = body.get('probes')
    if not isinstance(probes_value, list) or len(probes_value) > MAX_PROBES:
        raise Problem('invalid_backmarks', f'Supply at most {MAX_PROBES} probes')
    probes = []
    probe_ids = set()
    for item in probes_value:
        row = object_value(item, 'invalid_backmarks')
        if set(row) != {'probe_id', 'half_id', 'values'}:
            raise Problem('invalid_backmarks', 'A probe needs exactly probe_id, half_id and values')
        probe_id = text(row['probe_id'], 'probe_id', 'invalid_backmarks')
        if probe_id in probe_ids:
            raise Problem('invalid_backmarks', 'Repeated probe id')
        probe_ids.add(probe_id)
        half_id = text(row['half_id'], 'half_id', 'invalid_backmarks')
        if half_id not in registered:
            raise Problem('invalid_backmarks', 'A probe must sit on a registered cut')
        values = row['values']
        if not isinstance(values, dict) or set(values) != reading_ids:
            raise Problem('invalid_backmarks', 'Probe values must name every candidate reading exactly once')
        probes.append({'probe_id': probe_id, 'half_id': half_id,
                       'values': {reading_id: text(values[reading_id], 'value', 'invalid_backmarks')
                                  for reading_id in reading_ids}})
    return readings, probes


class BackmarkStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS batch_backmarks (
                batch_id TEXT PRIMARY KEY REFERENCES trial_batches,
                readings TEXT NOT NULL,
                probes TEXT NOT NULL
            )
        ''')

    def register(self, batch_id, readings, probes):
        self.db.execute(
            'INSERT INTO batch_backmarks (batch_id, readings, probes) VALUES (?, ?, ?) '
            'ON CONFLICT (batch_id) DO UPDATE SET readings = excluded.readings, probes = excluded.probes',
            (batch_id, json_text(readings), json_text(probes)),
        )
        return self.get(batch_id)

    def get(self, batch_id):
        row = self.db.execute('SELECT readings, probes FROM batch_backmarks WHERE batch_id = ?',
                              (batch_id,)).fetchone()
        if row is None:
            return None
        return {'readings': json.loads(row['readings']), 'probes': json.loads(row['probes'])}


def register_backmarks(db, body):
    batch_id = text(body.get('batch_id'), 'batch_id', 'invalid_backmarks')
    batch = BatchStore(db).get(batch_id)
    if batch.package is not None:
        raise Problem('sealed_batch', 'A sealed batch cannot change its back-mark readings', 409)
    readings, probes = parse_backmarks(batch, body)
    stored = BackmarkStore(db).register(batch_id, readings, probes)
    return {'batch_id': batch_id, **stored}
