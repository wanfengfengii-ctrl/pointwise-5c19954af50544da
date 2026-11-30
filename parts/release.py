import json
import sqlite3
from dataclasses import asdict, dataclass

from parts.extraction import PartContents, extract_parts
from score.notes import BusinessError, require_id, require_seat_name
from score.revisions import read_revision


@dataclass(frozen=True)
class PartRelease:
    release_id: int
    revision_id: int
    parts: list[PartContents]


def issue(db: sqlite3.Connection, revision_id) -> PartRelease:
    revision = read_revision(db, revision_id)
    parts = extract_parts(revision)
    cursor = db.execute('INSERT INTO releases(revision_id) VALUES (?)', (revision.revision_id,))
    release_id = cursor.lastrowid
    db.executemany(
        'INSERT INTO issued_parts(release_id, seat, contents) VALUES (?, ?, ?)',
        [(release_id, part.seat, json.dumps(asdict(part))) for part in parts],
    )
    return PartRelease(release_id, revision.revision_id, parts)


def read_release(db: sqlite3.Connection, release_id) -> PartRelease:
    require_id(release_id, 'release_id')
    row = db.execute('SELECT revision_id FROM releases WHERE id = ?', (release_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_release', 'release does not exist', 404)
    parts = db.execute(
        'SELECT contents FROM issued_parts WHERE release_id = ? ORDER BY seat', (release_id,),
    )
    return PartRelease(release_id, row['revision_id'], [PartContents.from_dict(json.loads(part['contents'])) for part in parts])


def read_part(db: sqlite3.Connection, release_id, seat) -> PartContents:
    require_seat_name(seat)
    release = read_release(db, release_id)
    return next(part for part in release.parts if part.seat == seat)
