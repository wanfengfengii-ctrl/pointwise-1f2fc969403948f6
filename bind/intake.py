import json
import sqlite3
from dataclasses import dataclass

from bind.eligibility import can_extend
from workbench import Problem, json_text, object_value, positive_integer, text


@dataclass(frozen=True)
class ReceivedPackage:
    intake_id: int
    batch_id: str
    snapshot: dict

    def by_half(self):
        return {entry['half_id']: entry for entry in self.snapshot['materials']}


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


def _read_choice(value, materials, slot):
    if not isinstance(value, list) or len(value) != 2:
        raise _bad_package('A join endpoint needs a half id and a direction')
    half, direction = value
    material = materials.get(text(half, 'half_id', 'bad_package'))
    if material is None or material['slot'] != slot or direction not in material['directions']:
        raise _bad_package('A join refers to a cut or direction outside its slot')
    return half, direction


def _validate_package(batch_id, value):
    package = object_value(value, 'bad_package')
    if set(package) != {'version', 'batch_id', 'plate_id', 'slots', 'materials', 'joins'}:
        raise _bad_package('Wrong package fields')
    if type(package['version']) is not int or package['version'] != 1 or package['batch_id'] != batch_id:
        raise _bad_package('The fixed package has the wrong version or batch')
    plate_id = positive_integer(package['plate_id'], 'plate_id', 'bad_package')
    slots = package['slots']
    if not isinstance(slots, list) or not slots or len(slots) % 2:
        raise _bad_package('The package requires complete dual-cut folios')
    expected = [f'{folio}-{cut}' for folio in range(1, len(slots) // 2 + 1) for cut in ('left', 'right')]
    if slots != expected:
        raise _bad_package('The physical cut slots are out of order')
    materials, parents = _read_materials(package, batch_id, plate_id, set(slots))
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
    if not can_extend(package, {}):
        raise _bad_package('No complete physical assembly is described by the package')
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
