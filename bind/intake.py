import json
import sqlite3
from dataclasses import dataclass

from assembly import assess_strategy, can_extend
from workbench import Problem, json_text, object_value, positive_integer, text


@dataclass(frozen=True)
class ReceivedPackage:
    intake_id: int
    batch_id: str
    snapshot: dict

    def by_half(self):
        return {entry['half_id']: entry for entry in self.snapshot['materials']}

    @property
    def is_ambiguous(self):
        return self.snapshot['version'] == 2

    def readings(self):
        return self.snapshot.get('readings', [])

    def probes(self):
        return self.snapshot.get('probes', [])


def _bad_package(message):
    return Problem('bad_package', message)


def _read_materials(package, batch_id, plate_id, slots):
    entries = package.get('materials')
    if not isinstance(entries, list) or not entries:
        raise _bad_package('A package needs its physical materials')
    materials = {}
    parents = {}
    cuts = set()
    for entry in entries:
        row = object_value(entry, 'bad_package')
        if set(row) != {'half_id', 'batch_id', 'plate_id', 'sheet_id', 'folio', 'cut',
                        'slot', 'origin', 'imprint', 'directions'}:
            raise _bad_package('Wrong material entry fields')
        half_id = text(row['half_id'], 'half_id', 'bad_package')
        sheet_id = text(row['sheet_id'], 'sheet_id', 'bad_package')
        imprint = text(row['imprint'], 'imprint', 'bad_package')
        text(row['origin'], 'origin', 'bad_package')
        folio = positive_integer(row['folio'], 'folio', 'bad_package')
        if row['batch_id'] != batch_id or type(row['plate_id']) is not int or row['plate_id'] != plate_id:
            raise _bad_package('Material is from a different batch or plate')
        cut = row['cut']
        if cut not in ('left', 'right'):
            raise _bad_package('Unknown physical cut')
        slot = f'{folio}-{cut}'
        if row['slot'] != slot or slot not in slots:
            raise _bad_package('The material slot contradicts its physical origin')
        if half_id in materials or (sheet_id, cut) in cuts:
            raise _bad_package('Repeated half or physical cut')
        source = (folio, imprint)
        if parents.setdefault(sheet_id, source) != source:
            raise _bad_package('Contradictory origins for one physical sheet')
        directions = row['directions']
        if (not isinstance(directions, list) or not directions
                or any(direction not in ('upright', 'turned') for direction in directions)
                or len(set(directions)) != len(directions)):
            raise _bad_package('Invalid mounting directions on a material')
        materials[half_id] = row
        cuts.add((sheet_id, cut))
    return materials, parents


def _read_slots(slots):
    if not isinstance(slots, list) or not slots or len(slots) % 2:
        raise _bad_package('The package requires complete dual-cut folios')
    expected = [f'{folio}-{cut}' for folio in range(1, len(slots) // 2 + 1) for cut in ('left', 'right')]
    if slots != expected:
        raise _bad_package('The physical cut slots are out of order')
    return slots


def _read_choice(value, materials, slot):
    if not isinstance(value, list) or len(value) != 2:
        raise _bad_package('A join endpoint needs a half id and a direction')
    half, direction = value
    material = materials.get(text(half, 'half_id', 'bad_package'))
    if material is None or material['slot'] != slot or direction not in material['directions']:
        raise _bad_package('A join refers to a cut or direction outside its slot')
    return half, direction


def _read_readings(entries, materials, slot_list):
    if not isinstance(entries, list) or not 2 <= len(entries) <= 4:
        raise _bad_package('An ambiguous package needs two to four candidate readings')
    readings = []
    seen = set()
    for entry in entries:
        row = object_value(entry, 'bad_package')
        if set(row) != {'reading_id', 'joins'}:
            raise _bad_package('A reading needs exactly reading_id and joins')
        reading_id = text(row['reading_id'], 'reading_id', 'bad_package')
        if reading_id in seen:
            raise _bad_package('Repeated reading id')
        seen.add(reading_id)
        joins = row['joins']
        if not isinstance(joins, list) or len(joins) != len(slot_list) - 1:
            raise _bad_package('A reading needs one join layer per boundary')
        for index, pairs in enumerate(joins):
            if not isinstance(pairs, list):
                raise _bad_package('A join layer must be a list of pairs')
            for pair in pairs:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise _bad_package('A join must name both adjoining choices')
                _read_choice(pair[0], materials, slot_list[index])
                _read_choice(pair[1], materials, slot_list[index + 1])
        readings.append({'reading_id': reading_id, 'joins': joins})
    return readings


def _read_probes(entries, materials, reading_ids):
    if not isinstance(entries, list) or len(entries) > 4:
        raise _bad_package('At most four probes may be registered')
    probes = []
    seen = set()
    for entry in entries:
        row = object_value(entry, 'bad_package')
        if set(row) != {'probe_id', 'half_id', 'values'}:
            raise _bad_package('A probe needs exactly probe_id, half_id and values')
        probe_id = text(row['probe_id'], 'probe_id', 'bad_package')
        if probe_id in seen:
            raise _bad_package('Repeated probe id')
        seen.add(probe_id)
        half_id = text(row['half_id'], 'half_id', 'bad_package')
        if half_id not in materials:
            raise _bad_package('A probe must sit on a delivered cut')
        values = row['values']
        if not isinstance(values, dict) or set(values) != reading_ids:
            raise _bad_package('Probe values must name every candidate reading exactly once')
        probes.append({'probe_id': probe_id, 'half_id': half_id,
                       'values': {reading: text(value, 'value', 'bad_package')
                                  for reading, value in values.items()}})
    return probes


def _validate_package(batch_id, value):
    package = object_value(value, 'bad_package')
    version = package.get('version')
    if type(version) is not int or version not in (1, 2):
        raise _bad_package('The fixed package has the wrong version')
    expected_fields = ({'version', 'batch_id', 'plate_id', 'slots', 'materials', 'joins'} if version == 1
                       else {'version', 'batch_id', 'plate_id', 'slots', 'materials', 'readings', 'probes'})
    if set(package) != expected_fields:
        raise _bad_package('Wrong package fields')
    if package['batch_id'] != batch_id:
        raise _bad_package('The fixed package has the wrong batch')
    plate_id = positive_integer(package['plate_id'], 'plate_id', 'bad_package')
    slots = _read_slots(package['slots'])
    materials, parents = _read_materials(package, batch_id, plate_id, set(slots))
    if version == 1:
        joins = package['joins']
        if not isinstance(joins, list) or len(joins) != len(slots) - 1:
            raise _bad_package('The package needs one join layer per boundary')
        for index, pairs in enumerate(joins):
            if not isinstance(pairs, list):
                raise _bad_package('A join layer must be a list of pairs')
            seen = set()
            for pair in pairs:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise _bad_package('A join must name both adjoining choices')
                left = _read_choice(pair[0], materials, slots[index])
                right = _read_choice(pair[1], materials, slots[index + 1])
                if (left, right) in seen:
                    raise _bad_package('Repeated join')
                seen.add((left, right))
        if not can_extend(slots, package['joins'], {}):
            raise _bad_package('No complete physical assembly is described by the package')
        return materials, parents
    readings = _read_readings(package['readings'], materials, slots)
    probes = _read_probes(package['probes'], materials, {reading['reading_id'] for reading in readings})
    if not assess_strategy(slots, materials, readings, probes, frozenset(),
                           [reading['reading_id'] for reading in readings]):
        raise _bad_package('The package cannot be finished from its physical empty state')
    return materials, parents



class IntakeStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS intakes (
                intake_id INTEGER PRIMARY KEY,
                batch_id TEXT NOT NULL UNIQUE,
                snapshot TEXT NOT NULL
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS received_sheets (
                sheet_id TEXT PRIMARY KEY,
                intake_id INTEGER NOT NULL REFERENCES intakes
            )
        ''')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS received_halves (
                half_id TEXT PRIMARY KEY,
                sheet_id TEXT NOT NULL REFERENCES received_sheets
            )
        ''')

    def receive(self, batch_id, package):
        materials, parents = _validate_package(batch_id, package)
        snapshot = json_text(package)
        existing = self.db.execute('SELECT intake_id, snapshot FROM intakes WHERE batch_id = ?',
                                   (batch_id,)).fetchone()
        if existing is not None:
            if existing['snapshot'] != snapshot:
                raise Problem('intake_conflict', 'This batch already has a different fixed snapshot', 409)
            return ReceivedPackage(existing['intake_id'], batch_id, json.loads(snapshot))
        cursor = self.db.execute('INSERT INTO intakes (batch_id, snapshot) VALUES (?, ?)',
                                 (batch_id, snapshot))
        try:
            self.db.executemany('INSERT INTO received_sheets VALUES (?, ?)',
                                [(sheet_id, cursor.lastrowid) for sheet_id in parents])
            self.db.executemany('INSERT INTO received_halves VALUES (?, ?)',
                                [(half_id, row['sheet_id']) for half_id, row in materials.items()])
        except sqlite3.IntegrityError as error:
            raise Problem('intake_conflict', 'A physical sheet or half has already been received', 409) from error
        return ReceivedPackage(cursor.lastrowid, batch_id, json.loads(snapshot))

    def get(self, intake_id):
        row = self.db.execute('SELECT batch_id, snapshot FROM intakes WHERE intake_id = ?', (intake_id,)).fetchone()
        if row is None:
            raise Problem('unknown_intake', 'No intake with this id', 404)
        return ReceivedPackage(intake_id, row['batch_id'], json.loads(row['snapshot']))
