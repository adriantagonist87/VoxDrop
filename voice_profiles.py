"""Private, per-user WeSpeaker references. No recordings are stored here."""
from contextlib import contextmanager, closing
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
import unicodedata
import uuid

ENCODER = 'wespeaker-resnet34-lm/6f10ff60898a1d185fa22e1d11e0bfa8a92efec811f11bca48cb8cafebefd929'
DIMENSION = 256
MAX_SAMPLES = 128
FORMAT = 'voxdrop.voice.v1'


def name_value(value):
    if not isinstance(value, str):
        raise ValueError('Ein Anzeigename wird benötigt.')
    name = unicodedata.normalize('NFC', value.strip())
    if not 1 <= len(name) <= 64 or any(unicodedata.category(c)[0] in 'CZ' and c != ' ' for c in name):
        raise ValueError('Bitte einen einzeiligen Anzeigenamen mit 1 bis 64 Zeichen eingeben.')
    return name


def unit(values):
    norm = math.sqrt(sum(x*x for x in values))
    if not math.isfinite(norm) or norm < 1e-8:
        raise ValueError('Unbrauchbarer Stimmvektor.')
    return [x / norm for x in values]


def centroid(vectors):
    return unit([sum(col) for col in zip(*vectors, strict=True)])


def checked_sample(sample):
    if not isinstance(sample, dict):
        raise ValueError('Ungültige Stimmprobe.')
    vector = sample.get('vector')
    windows = sample.get('windows')
    digest = sample.get('digest')
    if (not isinstance(vector, list) or len(vector) != DIMENSION or
            not all(type(x) in (float, int) and -1.001 <= x <= 1.001 for x in vector) or
            type(windows) is not int or not 3 <= windows <= 24 or
            not isinstance(digest, str) or len(digest) != 64 or
            any(c not in '0123456789abcdef' for c in digest)):
        raise ValueError('Die Stimmprobe hat ein ungültiges Format.')
    return dict(vector=unit(vector), windows=windows, digest=digest)


class VoiceStore:
    def __init__(self, profile):
        self.path = Path(profile) / 'voices' / 'profiles.sqlite3'

    @contextmanager
    def connect(self, *, write=False):
        if write:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=5)
        else:
            connection = sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro', uri=True)
        with closing(connection) as db, db:
            db.row_factory = sqlite3.Row
            if write:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA secure_delete=ON')
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, name TEXT NOT NULL, '
                           'name_key TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL)')
                db.execute('CREATE TABLE IF NOT EXISTS samples (id TEXT PRIMARY KEY, owner TEXT NOT NULL '
                           'REFERENCES profiles(id) ON DELETE CASCADE, digest TEXT NOT NULL UNIQUE, '
                           'windows INTEGER NOT NULL, vector TEXT NOT NULL, encoder TEXT NOT NULL)')
            yield db

    @staticmethod
    def require(db, identifier):
        row = db.execute('SELECT * FROM profiles WHERE id=?', (identifier,)).fetchone()
        if row is None:
            raise ValueError('Dieses Stimmprofil existiert nicht mehr.')
        return row

    def profiles(self):
        if not self.path.exists():
            return []
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                'SELECT p.id,p.name,p.enabled,count(s.id) AS count FROM profiles p '
                'LEFT JOIN samples s ON s.owner=p.id GROUP BY p.id ORDER BY p.name_key')]

    def samples(self, identifier):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                'SELECT id,windows FROM samples WHERE owner=? ORDER BY rowid', (identifier,))]

    def create(self, name, samples=()):
        name = name_value(name)
        identifier = uuid.uuid4().hex
        with self.connect(write=True) as db:
            try:
                db.execute('INSERT INTO profiles VALUES (?,?,?,1)', (identifier, name, name.casefold()))
            except sqlite3.IntegrityError as exc:
                raise ValueError('Dieser Anzeigename wird bereits verwendet.') from exc
            self._insert(db, identifier, samples)
        return identifier

    def rename(self, identifier, name):
        name = name_value(name)
        with self.connect(write=True) as db:
            self.require(db, identifier)
            try:
                db.execute('UPDATE profiles SET name=?,name_key=? WHERE id=?', (name, name.casefold(), identifier))
            except sqlite3.IntegrityError as exc:
                raise ValueError('Dieser Anzeigename wird bereits verwendet.') from exc

    def enable(self, identifier, enabled):
        with self.connect(write=True) as db:
            self.require(db, identifier)
            db.execute('UPDATE profiles SET enabled=? WHERE id=?', (bool(enabled), identifier))

    def remove(self, identifier, sample_id=None):
        with self.connect(write=True) as db:
            self.require(db, identifier)
            if sample_id is None:
                db.execute('DELETE FROM profiles WHERE id=?', (identifier,))
            else:
                db.execute('DELETE FROM samples WHERE owner=? AND id=?', (identifier, sample_id))

    def add(self, identifier, samples):
        with self.connect(write=True) as db:
            self.require(db, identifier)
            self._insert(db, identifier, samples)

    @staticmethod
    def _insert(db, identifier, samples):
        vectors = [json.loads(row[0]) for row in db.execute('SELECT vector FROM samples WHERE owner=?', (identifier,))]
        if len(vectors) + len(samples) > MAX_SAMPLES:
            raise ValueError(f'Pro Profil sind maximal {MAX_SAMPLES} Proben möglich.')
        for raw in samples:
            s = checked_sample(raw)
            if vectors and sum(a*b for a,b in zip(s['vector'], centroid(vectors), strict=True)) < .40:
                raise ValueError('Die Aufnahme passt nicht zu den bisherigen Proben dieses Profils.')
            try:
                db.execute('INSERT INTO samples VALUES (?,?,?,?,?,?)',
                           (uuid.uuid4().hex, identifier, s['digest'], s['windows'], json.dumps(s['vector']), ENCODER))
            except sqlite3.IntegrityError as exc:
                raise ValueError('Diese Aufnahme wurde bereits angelernt.') from exc
            vectors.append(s['vector'])

    def snapshot(self):
        if not self.path.exists():
            return []
        people = {}
        with self.connect() as db:
            for row in db.execute('SELECT p.id,p.name,s.vector FROM profiles p JOIN samples s ON s.owner=p.id '
                                  'WHERE p.enabled=1 AND s.encoder=? ORDER BY p.id,s.id', (ENCODER,)):
                people.setdefault(row['id'], (row['name'], []))[1].append(json.loads(row['vector']))
        return [dict(name=name, vector=centroid(vectors)) for name,vectors in people.values()]

    def export_file(self, identifier, path):
        with self.connect() as db:
            db.execute('BEGIN')
            name = self.require(db, identifier)['name']
            samples = [dict(vector=json.loads(r['vector']), windows=r['windows'], digest=r['digest'])
                       for r in db.execute('SELECT * FROM samples WHERE owner=? AND encoder=? ORDER BY rowid',
                                           (identifier, ENCODER))]
        if not samples:
            raise ValueError('Bitte zuerst eine Aufnahme anlernen.')
        path = Path(path)
        if path.suffix.casefold() != '.voxvoice':
            raise ValueError('Bitte eine Datei mit der Endung .voxvoice wählen.')
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf-8') as out:
                tmp = Path(out.name)
                json.dump(dict(format=FORMAT, encoder=ENCODER, name=name, samples=samples), out, allow_nan=False)
            os.replace(tmp, path)
        finally:
            if tmp: tmp.unlink(missing_ok=True)

    def import_file(self, path):
        with Path(path).open('rb') as stream:
            raw = stream.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('Die Stimmprofildatei ist zu groß.')
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get('format') != FORMAT or data.get('encoder') != ENCODER:
            raise ValueError('Dieses Profil ist mit dem installierten WeSpeaker-Modell nicht kompatibel.')
        samples = data.get('samples')
        if not isinstance(samples, list) or not 1 <= len(samples) <= MAX_SAMPLES:
            raise ValueError('Die Profildatei enthält keine gültige Sammlung von Proben.')
        return self.create(data.get('name'), samples)


def revision(people):
    if not people:
        return ''
    return sha256(json.dumps([ENCODER, people], sort_keys=True, allow_nan=False).encode()).hexdigest()
